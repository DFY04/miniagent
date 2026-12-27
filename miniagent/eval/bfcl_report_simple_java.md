# BFCL v4 · simple_java 评测报告

> 生成时间：2026-11-02 14:46:36　｜　用例 30 条　｜　模型 `qwen-plus`
> 数据来源：BFCL v4 官方仓库（simple_java）

## 总体指标

| 指标 | 值 | 说明 |
|---|---|---|
| **函数调用准确率** | **73.3%** (22/30) | 简化判分，规则见 `eval/bfcl.py` |
| 平均延迟 | 1.3161s | 单题一次 Agent.run |

## 失败分类

| 类型 | 条数 | 含义 |
|---|---|---|
| `wrong_arg:view` | 1 | 参数值不在可接受范围 |
| `wrong_arg:db2ViewBase` | 1 | 参数值不在可接受范围 |
| `wrong_arg:destination` | 1 | 参数值不在可接受范围 |
| `wrong_arg:multiPoint` | 1 | 参数值不在可接受范围 |
| `wrong_arg:root` | 1 | 参数值不在可接受范围 |
| `wrong_arg:config` | 1 | 参数值不在可接受范围 |
| `wrong_arg:resultSetType` | 1 | 参数值不在可接受范围 |
| `wrong_arg:builderExtractor` | 1 | 参数值不在可接受范围 |

## 失败明细

### #3　simple_java_2

- 问题：Help me generate the full SQL creation script with a header for a Firebird database view named 'EmployeeView', using a progress monitor `dbMonitor` and the original source 'SELECT * FROM Employee WHERE status = 'active''?
- 期望：`[{"FireBirdUtils.getViewSourceWithHeader": {"monitor": ["dbMonitor"], "view": ["EmployeeView"], "source": ["SELECT * FROM Employee WHERE status = 'active'"]}}]`
- 预测：`[{"FireBirdUtils.getViewSourceWithHeader": {"monitor": "dbMonitor", "source": "SELECT * FROM Employee WHERE status = 'active'", "view": {"name": "EmployeeView"}}}]`
- 原因：`wrong_arg:view`　耗时：1.3951s

### #5　simple_java_4

- 问题：Help me prepare a JDBC statement for a DB2 view named 'EmployeeView' within the schema 'HR' using an active JDBC session object `jdbcSession`?
- 期望：`[{"DB2ViewBaseDepCache.prepareObjectsStatement": {"session": ["jdbcSession"], "db2ViewBase": ["EmployeeView"]}}]`
- 预测：`[{"DB2ViewBaseDepCache.prepareObjectsStatement": {"db2ViewBase": {"viewName": "EmployeeView", "schemaName": "HR"}, "session": "jdbcSession"}}]`
- 原因：`wrong_arg:db2ViewBase`　耗时：1.3738s

### #8　simple_java_7

- 问题：Help me copy an NIO resource to a new path '/backup/data.txt' on the filesystem, ensuring that the copy operation overwrites any existing file at the destination, and track the progress using a progress monitor `progressTracker`?
- 期望：`[{"EFSNIOResource.copy": {"destination": ["new Path('/backup/data.txt')"], "force": [true], "monitor": ["progressTracker"]}}]`
- 预测：`[{"EFSNIOResource.copy": {"destination": {"path": "/backup/data.txt"}, "force": true, "monitor": "progressTracker"}}]`
- 原因：`wrong_arg:destination`　耗时：1.26s

### #10　simple_java_9

- 问题：Help me serialize a `MultiPoint` object with 5 points (1,2) (3,4) (5,6), (7,8) (9,10) into a ByteBuffer using 'XyzmMode.XYZ' for spatial data storage in a HANA database?
- 期望：`[{"writeMultiPoint": {"multiPoint": ["new MultiPoint(new Point[]{new Point(1, 2), new Point(3, 4), new Point(5, 6), new Point(7, 8), new Point(9, 10)})"], "xyzmMode": ["XyzmMode.XYZ"], "buffer": ["ByteBuffer.allocate(1024)"]}}]`
- 预测：`[{"writeMultiPoint": {"buffer": {"type": "ByteBuffer", "value": "ByteBuffer.allocate(1024)"}, "multiPoint": {"type": "MultiPoint", "value": [{"x": 1, "y": 2}, {"x": 3, "y": 4}, {"x": 5, "y": 6}, {"x": 7, "y": 8}, {"x": 9, "y": 10}]}, "xyzmMode": "XyzmMode.XYZ"}}]`
- 原因：`wrong_arg:multiPoint`　耗时：3.0889s

### #12　simple_java_11

- 问题：What is the value of the 'EnableExtensions' property in the Windows registry `WinReg` object under the HKEY_LOCAL_MACHINE root when checking the system policies for the DBeaver application?
- 期望：`[{"BasePolicyDataProvider.getRegistryPolicyValue": {"root": ["WinReg.HKEY_LOCAL_MACHINE"], "property": ["EnableExtensions"]}}]`
- 预测：`[{"BasePolicyDataProvider.getRegistryPolicyValue": {"property": "EnableExtensions", "root": "HKEY_LOCAL_MACHINE"}}]`
- 原因：`wrong_arg:root`　耗时：1.0733s

### #21　simple_java_20

- 问题：Help me update the HBase mapping configuration for a specific file named 'user-mapping.yml' with a new configuration object `newMappingConfig` that does not change the outer adapter key?
- 期望：`[{"HbaseAdapter.updateConfig": {"fileName": ["user-mapping.yml"], "config": ["newMappingConfig"]}}]`
- 预测：`[{"HbaseAdapter.updateConfig": {"config": {"newMappingConfig": "value"}, "fileName": "user-mapping.yml"}}]`
- 原因：`wrong_arg:config`　耗时：1.7014s

### #27　simple_java_26

- 问题：Help me create a callable statement for executing a stored procedure `CALL totalSales(?)` with a result set that is scroll insensitive, read only, and has a close cursors at commit holdability, using a proxy connection object `proxyConn`?
- 期望：`[{"ProxyConnection.prepareCall": {"sql": ["CALL totalSales(?)"], "resultSetType": ["ResultSet.TYPE_SCROLL_INSENSITIVE"], "concurrency": ["ResultSet.CONCUR_READ_ONLY"], "holdability": ["ResultSet.CLOSE_CURSORS_AT_COMMIT"]}}]`
- 预测：`[{"ProxyConnection.prepareCall": {"sql": "CALL totalSales(?)", "resultSetType": 1004, "concurrency": 1007, "holdability": 1}}]`
- 原因：`wrong_arg:resultSetType`　耗时：1.5514s

### #30　simple_java_29

- 问题：Help me test that the 'zipkin.collector.activemq.concurrency' property with a value of '10' is correctly applied to the ActiveMQCollector.Builder's concurrency setting when configuring a Zipkin server?
- 期望：`[{"propertyTransferredToCollectorBuilder": {"property": ["zipkin.collector.activemq.concurrency"], "value": ["10"], "builderExtractor": ["ActiveMQCollector.Builder::getConcurrency"]}}]`
- 预测：`[{"propertyTransferredToCollectorBuilder": {"property": "zipkin.collector.activemq.concurrency", "value": "10", "builderExtractor": "getConcurrency"}}]`
- 原因：`wrong_arg:builderExtractor`　耗时：1.6797s


## 全部用例

| # | id | 问题 | 期望函数 | 预测函数 | 结果 | 原因 | 耗时 |
|---|---|---|---|---|---|---|---|
| 1 | simple_java_0 | Help me initialize the G | `GeometryPresentation.createPresentation` | `GeometryPresentation.createPresentation` | ✅ | ok | 1.0846s |
| 2 | simple_java_1 | Help me generate SQL com | `SQLCompletionAnalyzer.makeProposalsFromObject` | `SQLCompletionAnalyzer.makeProposalsFromObject` | ✅ | ok | 1.5192s |
| 3 | simple_java_2 | Help me generate the ful | `FireBirdUtils.getViewSourceWithHeader` | `FireBirdUtils.getViewSourceWithHeader` | ❌ | wrong_arg:view | 1.3951s |
| 4 | simple_java_3 | Help me resolve a tables | `DB2Tablespace.resolveTablespaceReference` | `DB2Tablespace.resolveTablespaceReference` | ✅ | ok | 1.2198s |
| 5 | simple_java_4 | Help me prepare a JDBC s | `DB2ViewBaseDepCache.prepareObjectsStatement` | `DB2ViewBaseDepCache.prepareObjectsStatement` | ❌ | wrong_arg:db2ViewBase | 1.3738s |
| 6 | simple_java_5 | Help me initialize a pla | `PlainTextPresentation.createPresentation` | `PlainTextPresentation.createPresentation` | ✅ | ok | 0.9043s |
| 7 | simple_java_6 | Help me update the data  | `SpreadsheetPresentation.refreshData` | `SpreadsheetPresentation.refreshData` | ✅ | ok | 1.0783s |
| 8 | simple_java_7 | Help me copy an NIO reso | `EFSNIOResource.copy` | `EFSNIOResource.copy` | ❌ | wrong_arg:destination | 1.26s |
| 9 | simple_java_8 | Help me update the conte | `EFSNIOFile.setContents` | `EFSNIOFile.setContents` | ✅ | ok | 1.3113s |
| 10 | simple_java_9 | Help me serialize a `Mul | `writeMultiPoint` | `writeMultiPoint` | ❌ | wrong_arg:multiPoint | 3.0889s |
| 11 | simple_java_10 | Help me update the launc | `JNIBridge.setLauncherInfo` | `JNIBridge.setLauncherInfo` | ✅ | ok | 1.2594s |
| 12 | simple_java_11 | What is the value of the | `BasePolicyDataProvider.getRegistryPolicyValue` | `BasePolicyDataProvider.getRegistryPolicyValue` | ❌ | wrong_arg:root | 1.0733s |
| 13 | simple_java_12 | Help me change the curre | `ExasolExecutionContext.setCurrentSchema` | `ExasolExecutionContext.setCurrentSchema` | ✅ | ok | 1.0206s |
| 14 | simple_java_13 | Help me prepare a JDBC s | `AltibaseGrantee.prepareObjectsStatement` | `AltibaseGrantee.prepareObjectsStatement` | ✅ | ok | 1.5805s |
| 15 | simple_java_14 | In the SmartRefreshLayou | `FunGameBase.onFinish` | `FunGameBase.onFinish` | ✅ | ok | 1.0006s |
| 16 | simple_java_15 | Help me decode a 9-patch | `Res9patchStreamDecoder.decode` | `Res9patchStreamDecoder.decode` | ✅ | ok | 1.1747s |
| 17 | simple_java_16 | Help me create an `Invok | `InsnDecoder.invokePolymorphic` | `InsnDecoder.invokePolymorphic` | ✅ | ok | 0.9871s |
| 18 | simple_java_17 | Help me attach generic t | `GenericTypesVisitor.attachGenericTypesInfo` | `GenericTypesVisitor.attachGenericTypesInfo` | ✅ | ok | 1.0595s |
| 19 | simple_java_18 | Help me obtain the third | `SysRoleController.queryPageRoleCount` | `SysRoleController.queryPageRoleCount` | ✅ | ok | 1.0225s |
| 20 | simple_java_19 | Help me display the pers | `PersonController.personal` | `PersonController.personal` | ✅ | ok | 0.9324s |
| 21 | simple_java_20 | Help me update the HBase | `HbaseAdapter.updateConfig` | `HbaseAdapter.updateConfig` | ❌ | wrong_arg:config | 1.7014s |
| 22 | simple_java_21 | Help me handle an except | `SessionHandler.exceptionCaught` | `SessionHandler.exceptionCaught` | ✅ | ok | 1.0059s |
| 23 | simple_java_22 | Help me update the new s | `PmsProductServiceImpl.updateNewStatus` | `PmsProductServiceImpl.updateNewStatus` | ✅ | ok | 1.2313s |
| 24 | simple_java_23 | Help me obtain a list of | `SmsHomeNewProductServiceImpl.list` | `SmsHomeNewProductServiceImpl.list` | ✅ | ok | 1.3405s |
| 25 | simple_java_24 | Help me change the visib | `PmsProductCategoryController.updateShowStatus` | `PmsProductCategoryController.updateShowStatus` | ✅ | ok | 1.6872s |
| 26 | simple_java_25 | Help me update the sort  | `SmsHomeRecommendSubjectController.updateSort` | `SmsHomeRecommendSubjectController.updateSort` | ✅ | ok | 1.0632s |
| 27 | simple_java_26 | Help me create a callabl | `ProxyConnection.prepareCall` | `ProxyConnection.prepareCall` | ❌ | wrong_arg:resultSetType | 1.5514s |
| 28 | simple_java_27 | What are the indices of  | `TwoSum.twoSum` | `TwoSum.twoSum` | ✅ | ok | 1.2349s |
| 29 | simple_java_28 | Help me create a schedul | `configStorage.dynamicCredentialsScheduledExecutorService` | `configStorage.dynamicCredentialsScheduledExecutorService` | ✅ | ok | 1.6405s |
| 30 | simple_java_29 | Help me test that the 'z | `propertyTransferredToCollectorBuilder` | `propertyTransferredToCollectorBuilder` | ❌ | wrong_arg:builderExtractor | 1.6797s |

---

## 局限（必须知道）

- 简化判分：官方 checker 还处理类型转换器、日期特例、并行调用等。
- 只测「选函数 + 填参数」，不测工具执行结果；single 类只问一轮。
- parallel / parallel_multiple 未支持：需要一条消息里多个 function_call，MiniAgent 当前表达不了。
- 每题只跑一次（LLM 有随机性），严肃评测应跑 3 次取均值。