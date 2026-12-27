# BFCL v4 · simple_javascript 评测报告

> 生成时间：2026-11-02 14:47:16　｜　用例 30 条　｜　模型 `qwen-plus`
> 数据来源：BFCL v4 官方仓库（simple_javascript）

## 总体指标

| 指标 | 值 | 说明 |
|---|---|---|
| **函数调用准确率** | **76.7%** (23/30) | 简化判分，规则见 `eval/bfcl.py` |
| 平均延迟 | 1.2388s | 单题一次 Agent.run |

## 失败分类

| 类型 | 条数 | 含义 |
|---|---|---|
| `wrong_arg:store` | 1 | 参数值不在可接受范围 |
| `wrong_arg:items` | 1 | 参数值不在可接受范围 |
| `missing_arg:handleErrors` | 1 | 漏了必填参数 |
| `wrong_arg:labels` | 1 | 参数值不在可接受范围 |
| `wrong_arg:vertices` | 1 | 参数值不在可接受范围 |
| `wrong_arg:gravity` | 1 | 参数值不在可接受范围 |
| `wrong_arg:events` | 1 | 参数值不在可接受范围 |

## 失败明细

### #6　simple_javascript_5

- 问题：Given the manageReactState function, which encapsulates state management logic for React applications including shared state handling and performance optimization, write a line of code to initialize this function. Assume you have an initial state object `initialStateObject`, a map of reducer functions `reducersMap`, a logger middleware `loggerMiddleware`, and an application of middleware as enhancers. Also, assume the existence of custom hooks `useStateSelectorHook` and `useDispatchActionHook` for state access and updates within React components. Use applyMiddleware('myMiddleWare') as enhancers.
- 期望：`[{"manageReactState": {"store": [{"initialState": ["initialStateObject"], "reducers": ["reducersMap"], "middlewares": [["loggerMiddleware"]], "enhancers": [["applyMiddleware('myMiddleWare')"]]}], "context": ["React.createContext()"], "hooks": [{"useStateSelector": ["useStateSelectorHook"], "useDispatchAction": ["useDispatchActionHook"]}]}}]`
- 预测：`[{"manageReactState": {"store": {"initialState": {"initialStateObject": {}}, "reducers": {"reducersMap": {}}, "middlewares": ["loggerMiddleware"], "enhancers": ["applyMiddleware('myMiddleWare')"]}, "context": {}, "hooks": {"useStateSelectorHook": {}, "useDispatchActionHook": {}}}}]`
- 原因：`wrong_arg:store`　耗时：2.0555s

### #12　simple_javascript_11

- 问题：Help me sort a list of items  myItemList alphabetically and ascendingly, but place items with a status of 'urgent' at the top, assuming the list is an array of objects with 'name' and 'status' properties?
- 期望：`[{"prioritizeAndSort": {"items": ["myItemList"], "priorityStatus": ["urgent"], "ascending": [true]}}]`
- 预测：`[{"prioritizeAndSort": {"items": ["myItemList"], "priorityStatus": "urgent", "ascending": true}}]`
- 原因：`wrong_arg:items`　耗时：1.1381s

### #13　simple_javascript_12

- 问题：Help me implement a 'dataFetch' operation with an API endpoint URL of 'https://api.example.com/data', expecting the response to be a JSON object containing '{"key": "value"}', given a request configuration object '{"method": "GET"}'?
- 期望：`[{"performDataFetch": {"apiEndpoint": ["https://api.example.com/data"], "requestConfig": [{"method": ["GET"]}], "expectedResponse": [{"key": ["value"]}], "handleErrors": [true]}}]`
- 预测：`[{"performDataFetch": {"apiEndpoint": "https://api.example.com/data", "expectedResponse": {"key": "value"}, "requestConfig": {"method": "GET"}}}]`
- 原因：`missing_arg:handleErrors`　耗时：1.4817s

### #16　simple_javascript_15

- 问题：Help me generate a new ChartSeries with initial settings including axis labels `axisLabelsArray`, data points `dataPointsArray`, and a default color scheme `defaultColor`, and then integrate it into a specific chart layout `chartLayoutObject`?
- 期望：`[{"ChartSeriesGenerator": {"labels": ["axisLabelsArray"], "data": ["dataPointsArray"], "color": ["defaultColor"], "chartLayout": ["chartLayoutObject"]}}]`
- 预测：`[{"ChartSeriesGenerator": {"chartLayout": "chartLayoutObject", "color": "defaultColor", "data": ["dataPointsArray"], "labels": ["axisLabelsArray"]}}]`
- 原因：`wrong_arg:labels`　耗时：1.3476s

### #17　simple_javascript_16

- 问题：Help me compute the updated coordinates for a set of vertices (10, 15) and (20, 25) after rotating them around a pivot point (12, 17) by 30 degrees?
- 期望：`[{"rotateVertices": {"vertices": [[10.0, 15.0], [20.0, 25.0]], "pivot": [[12.0, 17.0]], "angle": [30.0]}}]`
- 预测：`[{"rotateVertices": {"vertices": [[10, 15], [20, 25]], "pivot": [12, 17], "angle": 30}}]`
- 原因：`wrong_arg:vertices`　耗时：1.3857s

### #19　simple_javascript_18

- 问题：What is the final velocity for an object in free fall after 5 seconds, given the gravity g and initial velocity 0?
- 期望：`[{"calculateFinalVelocity": {"time": [5.0], "gravity": [9.81], "initialVelocity": [0.0]}}]`
- 预测：`[{"calculateFinalVelocity": {"gravity": 9.8, "initialVelocity": 0, "time": 5}}]`
- 原因：`wrong_arg:gravity`　耗时：1.094s

### #30　simple_javascript_29

- 问题：Help me schedule a sequence of events where 'setupStage' uses setupStageFunction precedes 'cleanupStage' using cleanStageFunction, ensuring only 3 events can happen at the same time?
- 期望：`[{"EventScheduler": {"events": [{"setupStage": ["setupStageFunction"], "cleanupStage": ["cleanStageFunction"]}], "concurrencyLimit": [3.0]}}]`
- 预测：`[{"EventScheduler": {"events": {"setupStage": ["setupStageFunction"], "cleanupStage": ["cleanStageFunction", "setupStage"]}, "concurrencyLimit": 3}}]`
- 原因：`wrong_arg:events`　耗时：1.4388s


## 全部用例

| # | id | 问题 | 期望函数 | 预测函数 | 结果 | 原因 | 耗时 |
|---|---|---|---|---|---|---|---|
| 1 | simple_javascript_0 | Help me validate user in | `validateUserInput` | `validateUserInput` | ✅ | ok | 1.1326s |
| 2 | simple_javascript_1 | Help me extract all data | `getActiveDataEntries` | `getActiveDataEntries` | ✅ | ok | 1.1996s |
| 3 | simple_javascript_2 | Help me extract the last | `extractLastTransactionId` | `extractLastTransactionId` | ✅ | ok | 1.5323s |
| 4 | simple_javascript_3 | Help me send a 'submit'  | `submitAtCoordinate` | `submitAtCoordinate` | ✅ | ok | 1.3181s |
| 5 | simple_javascript_4 | Help me verify if an ema | `emailFormatValidator` | `emailFormatValidator` | ✅ | ok | 1.1013s |
| 6 | simple_javascript_5 | Given the manageReactSta | `manageReactState` | `manageReactState` | ❌ | wrong_arg:store | 2.0555s |
| 7 | simple_javascript_6 | Help me create a mapping | `mapTransitions` | `mapTransitions` | ✅ | ok | 0.9738s |
| 8 | simple_javascript_7 | In the context of analyz | `getNextKeyValues` | `getNextKeyValues` | ✅ | ok | 1.0265s |
| 9 | simple_javascript_8 | Help me determine if an  | `doesEmailInputExist` | `doesEmailInputExist` | ✅ | ok | 1.1409s |
| 10 | simple_javascript_9 | Help me analyze a JSON p | `validateApiResponse` | `validateApiResponse` | ✅ | ok | 1.3291s |
| 11 | simple_javascript_10 | Help me obtain a collect | `fetchSalesDepartmentRecords` | `fetchSalesDepartmentRecords` | ✅ | ok | 1.0083s |
| 12 | simple_javascript_11 | Help me sort a list of i | `prioritizeAndSort` | `prioritizeAndSort` | ❌ | wrong_arg:items | 1.1381s |
| 13 | simple_javascript_12 | Help me implement a 'dat | `performDataFetch` | `performDataFetch` | ❌ | missing_arg:handleErrors | 1.4817s |
| 14 | simple_javascript_13 | Help me generate a dynam | `DynamicChartGenerator` | `DynamicChartGenerator` | ✅ | ok | 1.0221s |
| 15 | simple_javascript_14 | Help me generate a data  | `chartDataAccessorFactory` | `chartDataAccessorFactory` | ✅ | ok | 1.411s |
| 16 | simple_javascript_15 | Help me generate a new C | `ChartSeriesGenerator` | `ChartSeriesGenerator` | ❌ | wrong_arg:labels | 1.3476s |
| 17 | simple_javascript_16 | Help me compute the upda | `rotateVertices` | `rotateVertices` | ❌ | wrong_arg:vertices | 1.3857s |
| 18 | simple_javascript_17 | Help me generate a notif | `generateNotificationHandler` | `generateNotificationHandler` | ✅ | ok | 1.3357s |
| 19 | simple_javascript_18 | What is the final veloci | `calculateFinalVelocity` | `calculateFinalVelocity` | ❌ | wrong_arg:gravity | 1.094s |
| 20 | simple_javascript_19 | Help me configure a Shad | `configureShaderMaterial` | `configureShaderMaterial` | ✅ | ok | 1.1288s |
| 21 | simple_javascript_20 | Help me add a 'click' ev | `buttonAddClickHandler` | `buttonAddClickHandler` | ✅ | ok | 1.158s |
| 22 | simple_javascript_21 | Help me locate a product | `findProductById` | `findProductById` | ✅ | ok | 1.1287s |
| 23 | simple_javascript_22 | Help me reset a state pr | `resetStateProperty` | `resetStateProperty` | ✅ | ok | 0.7586s |
| 24 | simple_javascript_23 | Help me generate an auth | `createAuthToken` | `createAuthToken` | ✅ | ok | 1.6434s |
| 25 | simple_javascript_24 | What is the best way to  | `getUniqueSorted` | `getUniqueSorted` | ✅ | ok | 1.1286s |
| 26 | simple_javascript_25 | Help me track the 'submi | `trackSubmitWithValidation` | `trackSubmitWithValidation` | ✅ | ok | 1.229s |
| 27 | simple_javascript_26 | Help me change the conte | `contentUpdater` | `contentUpdater` | ✅ | ok | 1.1957s |
| 28 | simple_javascript_27 | Help me validate an obje | `validateReactProp` | `validateReactProp` | ✅ | ok | 1.068s |
| 29 | simple_javascript_28 | Help me retrieve a list  | `filterBooksByAuthor` | `filterBooksByAuthor` | ✅ | ok | 1.252s |
| 30 | simple_javascript_29 | Help me schedule a seque | `EventScheduler` | `EventScheduler` | ❌ | wrong_arg:events | 1.4388s |

---

## 局限（必须知道）

- 简化判分：官方 checker 还处理类型转换器、日期特例、并行调用等。
- 只测「选函数 + 填参数」，不测工具执行结果；single 类只问一轮。
- parallel / parallel_multiple 未支持：需要一条消息里多个 function_call，MiniAgent 当前表达不了。
- 每题只跑一次（LLM 有随机性），严肃评测应跑 3 次取均值。