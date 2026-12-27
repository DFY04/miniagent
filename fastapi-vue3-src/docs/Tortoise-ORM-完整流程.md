# Tortoise ORM 完整流程：从空目录到能上线的 CRUD（学生管理实战）

> **这篇解决什么问题**：上一份《后端逐行精讲》讲的是"读这份代码、每一行为什么这么写"，
> 但它没有一条"从 0 到 1 走完 ORM 全流程"的主线——你照着它读懂了，却未必能独立从零搭出另一个模块。
> 这篇就是那条主线：**14 步，每步给出"做什么 / 为什么 / 代码 / 验收标准"**，全程用同一个例子（学生管理）串起来。
>
> **技术栈**：Tortoise-ORM 0.25.3 + aiomysql + MySQL 8.x + FastAPI（与项目一致）。
> 概念部分给出 Django ORM / SQLAlchemy 的对照（第 19 章），换框架时能迁移。
>
> **怎么用**：第一次通读第 0–8 章，动手跟着敲；第 9–15 章当手册，用到再翻；第 16 章是"复刻清单"，第 17 章是"别踩的坑"，第 18 章是练习。

---

## 0. 先想清楚：ORM 是什么，什么时候不该用

### 0.1 一行话定义

**ORM（Object-Relational Mapping）= 把"数据库表/行"映射成"Python 类/对象"，把 SQL 变成方法调用。**

```python
# 原生 SQL（aiomysql）
await cursor.execute("SELECT id, no, name FROM student WHERE no = %s", ("20231001",))
rows = await cursor.fetchall()          # list[tuple]
# 用的时候：row[2] 是姓名？字段顺序变了怎么办？

# ORM（Tortoise）
stu = await Student.get(no="20231001")   # 返回 Student 实例
print(stu.name)                          # 有类型、有补全、能重构
```

### 0.2 ORM 到底替你做了什么

| 事情 | 原生 SQL | ORM |
|---|---|---|
| 参数化 / 防注入 | 每个 `%s` 都要自己写对 | 自动（值永远走参数） |
| 表结构 ↔ 对象 | 手动 `row[3]` | 字段名直连属性 |
| 拼 WHERE 条件 | 字符串拼接、易错 | `filter(...)` 组合 |
| 结果类型 | tuple/dict | 模型实例（带类型提示） |
| 语法跨库 | MySQL 语法写死 | 换驱动即可（大部分） |
| 结构变更 | 手动写 ALTER | 迁移工具生成（Aerich） |
| 复杂查询/优化 | 随便写 | 可能被 ORM 限制 |

### 0.3 ORM 不替你做的事（新手最大误区）

1. **不替你设计表。** 字段类型、索引、唯一约束、范式，还是数据库设计的事。
2. **不替你保证性能。** N+1、缺索引、`SELECT *` 一把梭，ORM 全都照做。
3. **不替你写事务。** 多条写操作的一致性要自己包 `in_transaction()`。
4. **不替你管迁移。** 改模型 ≠ 改表；不生成迁移，数据库里什么都不会变。
5. **不是"不用学 SQL"。** 恰恰相反：看 `EXPLAIN`、判断索引是否命中，是 ORM 用得好不好的分水岭。

### 0.4 什么时候该用原生 SQL

- 复杂报表（多表 JOIN + 窗口函数 + 子查询）
- 极端性能路径（批量 upsert、`INSERT ... ON DUPLICATE KEY UPDATE`）
- 数据库特有功能（MySQL 全文索引、JSON 函数、GIS）
- 数据迁移脚本（一次性大批量处理）

判断标准：**业务 CRUD 用 ORM，分析/批量/特殊语法用原生 SQL**，两者不冲突——Tortoise 也支持 `Student.raw()`。

---

## 1. 完整流程总览：14 步

```
 ① 准备数据库（建库/账号/字符集/时区）
 ② 装依赖（tortoise-orm + 驱动）
 ③ 写配置 TORTOISE_ORM（连接串、池子、时区）
 ④ 定义模型（字段/约束/Meta）
 ⑤ 建表（SQL / generate_schemas / Aerich 迁移）
 ⑥ 初始化 ORM（lifespan / register_tortoise；连接是懒加载的）
 ⑦ CRUD 全流程（create / get / update / delete）
 ⑧ 查询进阶（lookup / Q / 分页 / 聚合 / values）
 ⑨ 关系建模（FK / O2O / M2M / 预取，解决 N+1）
 ⑩ 事务与并发（in_transaction / select_for_update / 唯一索引）
 ⑪ 接入 Web 框架（分层、Pydantic、异常映射、response_model）
 ⑫ 调试与排错（.sql() / explain() / 日志 / 错误码）
 ⑬ 测试（aiosqlite 内存库 + pytest-asyncio）
 ⑭ 性能与生产化（索引、深分页、池大小、迁移纪律）
```

每一步的"验收标准"我都写在该章末尾——**能通过验收再往下走**，否则后面全是玄学调试。

| 步骤 | 你会得到 | 常见卡点 |
|---|---|---|
| ①–③ | 能连上库的配置 | 库不存在(1049)、密码错(1045)、字符集乱码 |
| ④ | 模型类 | 忘记 `primary_key`、`null` 与 `default` 混淆 |
| ⑤ | 真实存在的表 | 改了模型没建表(1146)、改了字段没 ALTER(1054) |
| ⑥ | 应用能启动、能查库 | 懒连接导致"启动成功但请求 500" |
| ⑦–⑨ | 完整业务接口 | N+1、事务缺失、分页 total 错 |
| ⑩–⑪ | 能上线 | 并发重复插入、异常 500、泄露字段 |
| ⑫–⑭ | 能维护 | 测试污染生产库、连接池耗尽 |

---

## 2. 第 1 步：准备数据库

### 2.1 建库（字符集一步到位）

```sql
CREATE DATABASE IF NOT EXISTS fastapi_vue3
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;
```

- `utf8mb4`：真正的 4 字节 UTF-8，能存 emoji。MySQL 的 `utf8` 是 3 字节的残废版（别名 utf8mb3）。
- `utf8mb4_unicode_ci`：**大小写不敏感**（ci = case insensitive）。它会影响 `LIKE`/`=` 的行为——
  比如 `name = 'tom'` 能匹配 `'Tom'`。要区分大小写用 `utf8mb4_bin`。

### 2.2 建账号（别用 root 跑业务）

```sql
CREATE USER 'stu_app'@'localhost' IDENTIFIED BY '强密码';
GRANT SELECT, INSERT, UPDATE, DELETE ON fastapi_vue3.* TO 'stu_app'@'localhost';
FLUSH PRIVILEGES;
```

- 业务账号**不需要** DDL 权限（建表/改表交给迁移工具或 DBA）；
- 迁移账号可以单独给 `ALTER, CREATE, DROP, INDEX`；
- 连接串里别写 root/123456（本项目教学版就是这么写的，生产绝对不行）。

### 2.3 时区

- MySQL 服务端有自己的 `time_zone`；
- Tortoise 建连时会执行 `SET time_zone='+08:00'`（依据配置里的 `timezone`，见第 3 章）；
- 项目里统一约定：**数据库存 UTC 或统一偏移，Python 侧 `use_tz=True` 拿 aware datetime，展示时再转本地**。
  最忌讳"一半 UTC 一半本地"混着存。

### 2.4 验收

```sql
SHOW VARIABLES LIKE 'character_set_database';   -- utf8mb4
SHOW VARIABLES LIKE 'collation_database';       -- utf8mb4_unicode_ci
SELECT @@time_zone;                             -- +08:00
```

能连上、字符集对、时区明确 —— 通过。

---

## 3. 第 2 步：装依赖

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -U pip

# 核心（MySQL 驱动以 extra 方式带上）
.\.venv\Scripts\python -m pip install "tortoise-orm[aiomysql]"

# 本项目实际用到的其余包
.\.venv\Scripts\python -m pip install fastapi "uvicorn[standard]" pymysql cryptography

# 迁移工具（第 5 步用）
.\.venv\Scripts\python -m pip install aerich
```

为什么要 `pymysql` 和 `cryptography`：

- `aiomysql` **依赖 PyMySQL** 实现协议，所以 pymysql 是它的依赖，不用手动装也不会缺；
- MySQL 8 默认认证插件是 `caching_sha2_password`，需要 `cryptography` 才能完成认证，否则报
  `RuntimeError: 'cryptography' package is required for sha256_password or caching_sha2_password auth methods`。

依赖清单固定成文件（别依赖"我机器上能跑"）：

```text
# requirements.txt
fastapi>=0.115
uvicorn[standard]>=0.30
tortoise-orm[aiomysql]>=0.21
pymysql>=1.1
cryptography>=42
aerich>=0.8
```

### 验收

```powershell
.\.venv\Scripts\python -c "import tortoise, aiomysql, fastapi; print(tortoise.__version__, fastapi.__version__)"
```

---

## 4. 第 3 步：写配置 `TORTOISE_ORM`

### 4.1 最小可用版

```python
# settings.py
TORTOISE_ORM = {
    "connections": {
        "default": {
            "engine": "tortoise.backends.mysql",
            "credentials": {
                "host": "127.0.0.1",
                "port": 3306,
                "user": "stu_app",
                "password": "强密码",
                "database": "fastapi_vue3",
                "charset": "utf8mb4",
                "minsize": 1,
                "maxsize": 10,
            },
        },
    },
    "apps": {
        "models": {
            "models": ["models"],          # ← 要扫描的模块，必须能 import
            "default_connection": "default",
        },
    },
    "use_tz": True,
    "timezone": "Asia/Shanghai",
}
```

配置的完整逐键解释见《后端逐行精讲》第 1 章与第 9.1 节，这里只补三条"从零搭"最容易错的：

1. **`engine` 是模块路径，不是名字**。写 `"mysql"` 会 `ConfigurationError`。
2. **`models` 列表是"模块名"**，Tortoise 会 `import` 它并收集 `Model` 子类。
   所以启动目录必须在能被 import 的路径上（`sys.path` 里要有它所在的目录）。
3. **配置里 `use_tz`/`timezone` 优先于函数参数**（`config.get("use_tz", ...)`），写在这里就生效。

### 4.2 多连接（读写分离 / 多库）

```python
TORTOISE_ORM = {
    "connections": {
        "default": {...},                       # 主库
        "replica": {                            # 从库（只读）
            "engine": "tortoise.backends.mysql",
            "credentials": {...},
        },
    },
    "apps": {
        "models": {"models": ["models"], "default_connection": "default"},
    },
    "routers": ["routers.db_router"],           # 可选：自动读写分离路由
}
```

- 手动指定：`await Student.filter(...).using_db(connections.get("replica"))`；
- 事务内必须用**同一条连接**，别混；
- 从库有延迟（主从复制的 lag），"写完立刻读"必须走主库。

### 4.3 连接池怎么定大小

- `minsize`：常驻最小连接（1 就够）；
- `maxsize`：**同一时刻最多多少条 SQL 在跑**。
  经验公式：`maxsize ≈ 应用实例数 × (CPU 核数 × 2 + 磁盘数)`，再按压测调；
  例：4 个 worker × (4 核 × 2) = 32。
- 太小 → 请求排队（延迟升高）；太大 → MySQL 端连接风暴、内存和调度开销。
- 监控指标：池等待时间、`Threads_connected`、MySQL `max_connections`。

### 4.4 敏感性：密码别进代码

```python
import os
"password": os.getenv("DB_PASSWORD"),   # 或 pydantic-settings 读 .env
```

### 验收

`python -c "from settings import TORTOISE_ORM; print(TORTOISE_ORM['apps'])"` 能打印；
启动 Tortoise 后 `TORTOISE_ORM` 无 `ConfigurationError`。

---

## 5. 第 4 步：定义模型

### 5.1 最小模型

```python
# models.py
from tortoise import fields
from tortoise.models import Model


class Student(Model):
    id = fields.IntField(primary_key=True)
    no = fields.CharField(max_length=20, unique=True)
    name = fields.CharField(max_length=50)
    clazz = fields.CharField(max_length=50, null=True)
    phone = fields.CharField(max_length=20, null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "student"                  # ✅ 正确键名是 table（不是 table_name）
        ordering = ["-id"]                 # 默认排序（可选）
        indexes = (("clazz",),)            # 复合索引（可选）
```

### 5.2 字段类型全表（Tortoise 0.25）

| 字段类 | Python 类型 | MySQL 列 | 说明 |
|---|---|---|---|
| `IntField` | `int` | `INT` | 自增主键常用 |
| `BigIntField` | `int` | `BIGINT` | 大表主键/大数 |
| `SmallIntField` | `int` | `SMALLINT` | 小范围枚举 |
| `CharField(max_length)` | `str` | `VARCHAR(n)` | 必填 `max_length` |
| `TextField` | `str` | `LONGTEXT` | 长文本 |
| `BooleanField` | `bool` | `BOOL`（= `TINYINT(1)`） | |
| `DecimalField(max_digits, decimal_places)` | `Decimal` | `DECIMAL` | 金额**必须**用它，别用 float |
| `FloatField` | `float` | `DOUBLE` | 精度不保证 |
| `DatetimeField` | `datetime` | `TIMESTAMP` | `auto_now_add` / `auto_now`；MySQL 的 `TIMESTAMP` 有 2038 上限、且按会话时区转换（Tortoise 建连时会 `SET time_zone`） |
| `DateField` / `TimeField` | `date` / `time` | `DATE` / `TIME` | |
| `TimeDeltaField` | `timedelta` | `BIGINT` | 存秒/微秒 |
| `JSONField` | `dict/list` | `JSON` | MySQL 5.7+ |
| `UUIDField` | `UUID` | `CHAR(36)` | 对外 ID、防枚举 |
| `BinaryField` | `bytes` | `BLOB` | |
| `IntEnumField` / `CharEnumField` | `Enum` | 对应整型/字符串 | 枚举建模用 |

关系字段（第 9 章详讲）：`ForeignKeyField`、`OneToOneField`、`ManyToManyField`。

### 5.3 字段选项全表

| 选项 | 作用 | 坑 |
|---|---|---|
| `primary_key=True` | 主键 | 不写会自造 `id` 字段 |
| `null=True` | 允许 NULL | 与"业务必填"无关，业务必填靠校验 |
| `default=...` | 默认值（可为 callable） | `default=datetime.now` 别加括号（否则所有行同一时间） |
| `unique=True` | 唯一索引 | 并发防重的**唯一可靠手段** |
| `db_index=True` | 普通索引 | 老写法 `index=` 已弃用 |
| `source_field="db_col"` | Python 属性名 ≠ 列名时 | 迁移/手写 SQL 要一致 |
| `generated=True` | 数据库生成（如自增、生成列） | INSERT 时不会带它 |
| `description="..."` | 注释，进建表 DDL | |
| `validators=[...]` | 写入前校验 | 只在 ORM 路径生效，绕过 ORM 不生效 |

### 5.4 `Meta` 全表

| 选项 | 例子 | 作用 |
|---|---|---|
| `table` | `"student"` | 表名（不写=类名小写） |
| `ordering` | `["-id"]` | 默认 ORDER BY（QuerySet 未指定时生效） |
| `unique_together` | `(("clazz","no"),)` | 复合唯一 |
| `indexes` | `(("clazz",),)` | 复合索引 |
| `abstract` | `True` | 抽象基类（不建表，字段被子类继承） |
| `app` | `"models"` | 指定所属 app（多 app 时） |
| `table_description` | `"学生信息"` | 表注释 |

**抽象基类**很实用（多个表都有创建/更新时间）：

```python
class Base(Model):
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        abstract = True


class Student(Base):      # 自动带上两个时间字段
    ...
```

### 5.5 主键策略怎么选

| 策略 | 写法 | 优点 | 缺点 |
|---|---|---|---|
| 自增 INT | `IntField(primary_key=True)` | 简单、聚簇索引快、体积小 | 可被枚举、暴露业务量、分库分表难 |
| 自增 BIGINT | `BigIntField(primary_key=True)` | 同上，范围大 | 同上 |
| UUID | `UUIDField(primary_key=True)` | 不可枚举、分布式友好 | 索引大、随机写导致页分裂（用 UUIDv7 更友好） |
| 业务主键 | `CharField(primary_key=True)` | 天然唯一 | 业务键会变时灾难 |

教学/内部系统：自增 INT 足够；对外暴露 ID 用 UUID 或对外只暴露业务编号（学号）。

### 5.6 验收

```python
from models import Student
print(Student._meta.db_table)        # student
print(Student._meta.fields_map)      # 字段集合
print(Student._meta.db_fields)       # 有列的字段
print(Student._meta.pk_attr)         # id
```

---

## 6. 第 5 步：建表（三条路线，别选错）

> **核心认知：定义模型 ≠ 建表。** `models.py` 只是"描述"，数据库里没表就是 `(1146, Table doesn't exist)`。
> 三条路线按场景选。

### 6.1 路线 A：手写 SQL（本项目用的）

```sql
CREATE TABLE student (
  id INT NOT NULL AUTO_INCREMENT COMMENT 'ID',
  no VARCHAR(20) NOT NULL COMMENT '学号',
  name VARCHAR(50) NOT NULL COMMENT '姓名',
  clazz VARCHAR(50) NULL COMMENT '班级',
  phone VARCHAR(20) NULL COMMENT '手机',
  created_at DATETIME(6) NOT NULL COMMENT '创建时间',
  PRIMARY KEY (id),
  UNIQUE KEY uk_student_no (no)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
```

- 优点：完全可控、可评审、可进版本库；适合"表已存在/由 DBA 管理"的项目；
- 缺点：**手写和模型容易漂移**（改了模型忘了 ALTER → 1054 Unknown column）；
- 纪律：SQL 文件和模型必须一起改，且 SQL 要能重复执行（`DROP TABLE IF EXISTS` / 幂等迁移）。
- ⚠️ 类型对齐：Tortoise 的 `DatetimeField` 在 MySQL 下生成的是 `TIMESTAMP`（有 2038 上限），
  上面手写用了 `DATETIME(6)`（无 2038 限制，生产更常用）。两者都能用，但**要选一种并保持一致**；
  用 Aerich 迁移时以它生成的类型为准，别手工改成另一种，否则每次 diff 都会打架。

### 6.2 路线 B：`generate_schemas`（只适合开发/测试）

```python
register_tortoise(
    app, config=TORTOISE_ORM,
    generate_schemas=True,      # ← 启动时按模型建表（表存在则跳过）
    add_exception_handlers=True,
)
```

- 优点：零成本，模型改完重启就有了；
- 缺点：**不会改已有表**（字段删改不管）、无版本记录、生产禁用；
- 适用：本地 demo、SQLite 内存测试。

### 6.3 路线 C：Aerich 迁移（推荐，工程化唯一正确答案）

```powershell
# 1) 装好后初始化：生成 migrations/ 目录和 pyproject.toml 配置
aerich init -t settings.TORTOISE_ORM

# 2) 首次建表（把当前模型同步成数据库结构）
aerich init-db

# 3) 之后每次改模型：
aerich migrate --name add_phone_column     # 生成迁移文件（不执行）
aerich upgrade                             # 执行迁移
aerich downgrade                           # 回滚上一个版本
aerich history                             # 迁移历史
aerich heads                               # 当前版本
```

`aerich init` 会在 `pyproject.toml` 写入：

```toml
[tool.aerich]
tortoise_orm = "settings.TORTOISE_ORM"
location = "./migrations"
src_folder = "./."
```

并且要求在 `TORTOISE_ORM["apps"]` 里加一个 aerich 自己的 app：

```python
"apps": {
    "models": {"models": ["models"], "default_connection": "default"},
    "aerich": {"models": ["aerich.models"], "default_connection": "default"},
},
```

**迁移铁律**（踩一次就记住了）：

1. 生产环境**只允许** `aerich upgrade`，禁止手工改表；
2. 迁移文件进 Git，与代码同一 PR；
3. 改字段名 = 删列 + 加列（**数据会丢**），要保数据就自己写"加新列 → 回填 → 删旧列"的三步迁移；
4. 每次上线前在**预发库**跑一遍 upgrade/downgrade；
5. 迁移和代码发布要**向后兼容**（先加列、再发代码、最后删列）。

> 三条路线怎么选：**新项目选 C；维护存量库选 A（或先 A 再切 C）；只做 demo 选 B。**

### 6.4 怎么确认表和模型对上了

```python
# 打印 Tortoise 认为的建表语句（逆向核对用）
from tortoise import connections
from tortoise.utils import get_schema_sql

print(get_schema_sql(connections.get("default"), safe=True))
```

> 注意：是 `tortoise.utils.get_schema_sql(client, safe)`，**不是** `Tortoise.get_schema_sql(...)`（后者的调用形式不存在）。
> `connections.get("default")` 需要先 `Tortoise.init` 过。

再和 `SHOW CREATE TABLE student;` 对比。字段名/类型/可空不一致，就是后面 1054 / 数据错位的根源。

### 6.5 验收

- `SHOW TABLES;` 能看到 `student`（和 `aerich` 相关表）；
- `SHOW CREATE TABLE student;` 与模型字段一一对应；
- 改一个字段后，迁移能生成 diff 并成功 upgrade。

---

## 7. 第 6 步：初始化与生命周期（连接什么时候建、什么时候关）

### 7.1 `Tortoise.init` 到底做了什么

```python
await Tortoise.init(config=TORTOISE_ORM)
```

四件事（顺序固定）：

1. 解析 `connections`：为每条连接创建驱动客户端对象（**不建 TCP 连接**）；
2. 设置时区：`use_tz` / `timezone`；
3. import `apps.models` 里的模块，收集所有 `Model` 子类，建立 `_meta`；
4. 记录 `_inited = True`。

**关键事实：`Tortoise.init` 不会连数据库。** 连接池是"第一次执行 SQL 时"才真正建立的（懒加载）。
所以：**MySQL 没启动，应用照样能启动成功**，直到第一个请求才 500。

### 7.2 三种接法

**A. FastAPI 项目（最常用）**

```python
# main.py
from fastapi import FastAPI
from tortoise.contrib.fastapi import register_tortoise
from settings import TORTOISE_ORM

app = FastAPI()

register_tortoise(
    app,
    config=TORTOISE_ORM,
    generate_schemas=False,
    add_exception_handlers=False,     # 新版推荐下面这种写法
)
```

等价的、不弃用的写法：

```python
from fastapi import FastAPI
from tortoise.contrib.fastapi import tortoise_exception_handlers

app = FastAPI(exception_handlers=tortoise_exception_handlers())
```

**B. 手写 lifespan（想自己控制顺序时）**

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI
from tortoise import Tortoise, connections
from settings import TORTOISE_ORM


@asynccontextmanager
async def lifespan(app: FastAPI):
    await Tortoise.init(config=TORTOISE_ORM)      # 启动
    # await Tortoise.generate_schemas()           # 仅开发/测试
    yield
    await connections.close_all()                 # 关闭（释放所有连接）


app = FastAPI(lifespan=lifespan)
```

**C. 脚本 / 命令行 / 定时任务**

```python
import asyncio
from tortoise import Tortoise, connections
from settings import TORTOISE_ORM


async def main():
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        students = await Student.all()
        print(len(students))
    finally:
        await connections.close_all()


asyncio.run(main())
```

> 脚本里千万别用 `asyncio.get_event_loop().run_until_complete(...)` 的老写法；
> 一定是 `asyncio.run()` 包住整个流程，循环退出前 `close_all()`。

### 7.3 连接池的真实生命周期

```
应用启动
  └─ Tortoise.init          → 只创建客户端对象
       ↓
第一次 SQL（任意 CRUD）
  └─ PoolConnectionWrapper → await aiomysql.create_pool()
       ├─ 建 minsize 条连接
       ├─ 执行 SET time_zone
       └─ 之后每条 SQL：借一条 → 执行 → 归还
       ↓
应用关闭
  └─ connections.close_all() → 关池、关所有 socket
```

三个推论：

1. **启动快**：不用等 MySQL；
2. **第一个请求慢一点**（要建连），之后常态；
3. **`reload=True` 每次热重载都会重建进程 → 重建连接池**。所以"改代码后第一条 SQL 变慢"是正常的。

### 7.4 多进程 / 多 worker 的坑

- `uvicorn --workers 4`：4 个**独立进程**，每个进程**各有一个连接池**。
  所以 `maxsize=10 + 4 workers` = 最多 40 条数据库连接，别把总连接数算漏。
- 不要在 `gunicorn preload` 模式里先建连接再 fork —— 子进程会共享同一个 socket，导致串包/报错。
- 异步代码绑定事件循环：**一个连接池只能被创建它的那个事件循环使用**。
  多线程里跑异步代码会出 `RuntimeError: Event loop is closed`。

### 7.5 验收

```python
# 1) 应用能启动
# 2) 访问任一接口成功（说明池已建立）
# 3) MySQL 上能看到连接：
#    SHOW PROCESSLIST;   → 应该有 stu_app 的连接
# 4) Ctrl+C 后 PROCESSLIST 里的连接消失
```

---

## 8. 第 7 步：CRUD 全流程（每个操作 → SQL → 什么时候用）

> 本章的 SQL 都是 MySQL 方言实测（方法同《逐行精讲》第 12 章）。
> 约定：`Student` 就是第 5 章那个模型。

### 8.1 Create：插入数据的 5 种写法

**① `Model.create(**kwargs)` —— 最常用**

```python
stu = await Student.create(no="20231001", name="张三", clazz="计科1班")
print(stu.id)     # 自增 id 已回填
```

```sql
INSERT INTO `student` (`no`,`name`,`clazz`,`phone`,`created_at`)
VALUES (%s,%s,%s,%s,%s)
```

- 返回**带主键的实例**；
- 所有非自增列都会出现在 INSERT 里，没传的写 `NULL`（或模型默认值）——所以数据库列的 `DEFAULT` 不生效；
- `created_at` 由 `auto_now_add` 在 Python 侧生成，不是数据库 `CURRENT_TIMESTAMP`。

**② `Student(...)` + `await obj.save()`**

```python
stu = Student(no="20231002", name="李四")
await stu.save()            # 等价于 create；内部按 _saved_in_db 判断 INSERT/UPDATE
```

适合"先构造对象、后面再填字段"的场景。注意 `save()` 既可 INSERT 也可 UPDATE，容易误用（想强制插入用 `save(force_create=True)`）。

**③ `bulk_create` —— 批量导入**

```python
objs = [Student(no=f"2023{i:04d}", name=f"学生{i}") for i in range(1, 1001)]
await Student.bulk_create(objs, batch_size=200)
```

```sql
INSERT INTO `student` (`no`,...) VALUES (%s,...),(%s,...),(%s,...)  -- 一条 SQL 多组值
```

- 1000 条 ≈ 5 条 SQL（batch_size=200），比循环 `create`（1000 条 SQL）快两个数量级；
- MySQL 下**不会**回填自增 id（批量插入只返回 lastrowid）；
- `ignore_conflicts=True` 可跳过唯一键冲突（但会吞掉其他错误，慎用）。

**④ `get_or_create` —— 幂等的"没有就建"**

```python
stu, created = await Student.get_or_create(
    no="20231001",
    defaults={"name": "张三", "clazz": "计科1班"},
)
```

```sql
SELECT ... FROM `student` WHERE `no`=%s LIMIT %s(2)     -- 先查
INSERT INTO `student` ...                               -- 没有才插
```

- 返回 `(实例, 是否新建)`；
- **并发下仍可能重复插入**（两个人同时"查不到"），真正的防线是唯一索引 + 捕获 `IntegrityError`。

**⑤ `update_or_create` —— 有则更新、无则创建**

```python
stu, created = await Student.update_or_create(
    no="20231001",
    defaults={"name": "张三丰", "clazz": "计科2班"},
)
```

适合"同步外部数据"的 ETL 场景，不适合纯新增（会把别人的数据覆盖掉）。

### 8.2 `save()` 的完整语义（最容易用错）

```python
await stu.save()                                  # 全字段 UPDATE（或 INSERT）
await stu.save(update_fields=["name", "phone"])   # 只更新这两列（推荐）
await stu.save(force_create=True)                 # 强制 INSERT
await stu.save(force_update=True)                 # 强制 UPDATE（不存在会报错）
```

| 场景 | 写法 | 说明 |
|---|---|---|
| 只改一个字段 | `save(update_fields=["name"])` | SQL 里只有一列，避免覆盖并发修改的其他字段 |
| 并发下自增/计数 | `update(field=F("field") + 1)` | 见 8.4，别读出来加 1 再存 |
| 想拿数据库最新值 | `await stu.refresh_from_db()` | 重新 SELECT 一遍覆盖内存值 |
| 只关心部分列 | `Student.filter(...).only("id", "name")` | 惰性加载其余字段（误用会 `AttributeError`） |

> `auto_now=True` 字段只在 `save()` 路径更新；`QuerySet.update()` **不会**动它。

### 8.3 Read：查询的 6 个入口

| 方法 | 返回 | SQL | 查不到时 | 用在哪 |
|---|---|---|---|---|
| `await Student.all()` | `list[Student]` | `SELECT ...`（可带默认 ordering） | `[]` | 全量/小表 |
| `await Student.filter(**kw)` | `list[Student]` | `SELECT ... WHERE ...` | `[]` | 条件查询（**主力**） |
| `await Student.get(**kw)` | `Student` | `SELECT ... LIMIT 2` | 抛 `DoesNotExist` | 唯一键查询，且"没有就是错" |
| `await Student.get_or_none(**kw)` | `Student \| None` | `SELECT ... LIMIT 2` | `None` | 判重、可选查询 |
| `await Student.filter(...).first()` | `Student \| None` | `SELECT ... LIMIT 1` | `None` | 只要第一条 |
| `await Student.filter(...).exists()` | `bool` | `SELECT 1 ... LIMIT 1` | `False` | 只判断存在，最省流量 |

```python
# 最常用的组合：条件 + 排序 + 分页
rows = await Student.filter(clazz="计科1班").order_by("-id").offset(10).limit(5)
total = await Student.filter(clazz="计科1班").count()
```

### 8.4 Update：改数据的 4 种写法

**① `QuerySet.update(**kwargs)` —— 一条 SQL，推荐**

```python
affected = await Student.filter(id=1).update(name="青哥哥")
```

```sql
UPDATE `student` SET `name`=%s WHERE `id`=%s
```

- 返回受影响行数，不返回对象；
- **不触发** `auto_now`、不触发信号、不校验模型级 `validators`；
- 适合按条件批量改。

**② 实例改 + `save(update_fields=...)`**

```python
stu = await Student.get(id=1)
stu.name = "青哥哥"
await stu.save(update_fields=["name"])
```

- 需要对象上下文（比如同时改关联对象）时用；
- 两条 SQL（SELECT + UPDATE），并发下有"丢失更新"风险（读到的旧值覆盖别人刚写的值）。

**③ `F` 表达式 —— 原子自增/累加（并发安全）**

```python
from tortoise.expressions import F

await Student.filter(id=1).update(score=F("score") + 10)
```

```sql
UPDATE `student` SET `score`=(`score` + 10) WHERE `id`=%s
```

- 计算在**数据库里**做，不存在"读-改-写"竞态；
- 积分、库存、计数场景的标配。

**④ `bulk_update` —— 批量更新**

```python
students = await Student.all()
for s in students:
    s.score += 1
await Student.bulk_update(students, fields=["score"], batch_size=200)
```

### 8.5 Delete：删数据的 3 种写法

```python
# ① 按条件批量删（返回行数）
n = await Student.filter(clazz="已撤销").delete()

# ② 删单个实例（会先确认它存在）
stu = await Student.get(id=1)
await stu.delete()

# ③ 软删除（生产推荐）
# 模型加 is_deleted = fields.BooleanField(default=False)
# 查询时统一 .filter(is_deleted=False)，删除时 .update(is_deleted=True)
```

| 方式 | SQL 条数 | 幂等 | 适用 |
|---|---|---|---|
| `filter().delete()` | 1 | ✅（删不存在返回 0） | 批量/按 id |
| `instance.delete()` | 2（含 SELECT） | ❌（不存在抛 DoesNotExist） | 已有实例时 |
| 软删除 | 1 | ✅ | 需要留痕/恢复/合规 |

### 8.6 一个可以复制运行的完整脚本

```python
import asyncio
from tortoise import Tortoise, connections
from settings import TORTOISE_ORM
from models import Student


async def main():
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        # Create
        stu = await Student.create(no="20239999", name="测试生")
        print("created:", stu.id)

        # Read
        one = await Student.get(no="20239999")
        print("read:", one.name)

        # Update
        await Student.filter(id=one.id).update(name="测试生2")
        await one.refresh_from_db()
        print("updated:", one.name)

        # Delete
        n = await Student.filter(id=one.id).delete()
        print("deleted rows:", n)
    finally:
        await connections.close_all()


asyncio.run(main())
```

### 8.7 验收

- 五个 CRUD 都能跑通，并且每步的 SQL 能用 `.sql()` 对上（第 12 章教怎么看）；
- 能说清 `create` 与 `save` 的区别、`update()` 与 `save(update_fields)` 的区别；
- 知道并发自增必须用 `F`，不能"查出来 +1 再存"。

---

## 9. 第 8 步：查询进阶（lookup / Q / 分页 / 聚合 / 性能）

### 9.1 lookup 全表（`字段__后缀`）

| 写法 | 生成 SQL | 说明 |
|---|---|---|
| `filter(name="张三")` | `= %s` | 精确（`utf8mb4_unicode_ci` 下不区分大小写） |
| `filter(name__iexact="tom")` | `UPPER(...) = UPPER(%s)` | 显式忽略大小写 |
| `filter(name__contains="三")` | `CAST(... AS CHAR) LIKE %s`（值 `%三%`） | 包含；通配符已转义 |
| `filter(name__icontains="tom")` | `UPPER(...) LIKE UPPER(%s)` | 忽略大小写包含 |
| `filter(name__startswith="张")` | `LIKE '张%'` | 前缀 |
| `filter(name__endswith="丰")` | `LIKE '%丰'` | 后缀 |
| `filter(name__search="张")` | MySQL 下是 `MATCH(name) AGAINST('张')` | **必须自己建 FULLTEXT 索引**，否则报 `Can't find FULLTEXT index matching the column list` |
| `filter(id__in=[1,2,3])` | `IN (1,2,3)` | 批量 |
| `filter(id__not_in=[...])` | `NOT IN (...)` | |
| `filter(id__gt=10)` / `gte` / `lt` / `lte` | `>` `>=` `<` `<=` | 范围 |
| `filter(id__range=(1,10))` | `BETWEEN 1 AND 10` | 闭区间 |
| `filter(phone__isnull=True)` | `IS NULL` | 空值 |
| `filter(phone__not_isnull=True)` | `IS NOT NULL` | |
| `filter(created_at__year=2026)` | `EXTRACT(YEAR FROM ...) = 2026` | 日期部件（year/month/day/hour/minute/second） |
| `filter(name__posix_regex="^张")` | `REGEXP '^张'` | MySQL 正则 |
| `filter(data__contains={...})`（JSON） | `JSON_CONTAINS` | JSON 字段专用 |

**两个必须知道的性能事实：**

1. `contains` 生成的 `CAST(name AS CHAR) LIKE '%三%'`：**前后都有 `%`，任何索引都用不上**（全表扫）。
   数据量大时考虑：全文索引（FULLTEXT）、搜索引擎（ES/Meilisearch）、或去掉前后通配改前缀匹配。
2. 即使 `startswith`（`CAST(...) LIKE '张%'`），**列上套了 CAST，普通索引也会失效**；
   真要用索引：MySQL 8.0.13+ 建函数索引
   `ALTER TABLE student ADD INDEX idx_name_char ((CAST(name AS CHAR(50))));`
   或者改用原生 SQL/生成列。

### 9.2 `Q` 对象：OR / NOT / 复杂组合

```python
from tortoise.expressions import Q

# 姓名包含"张" 或 学号包含"2023"
rows = await Student.filter(Q(name__contains="张") | Q(no__contains="2023"))

# 组合：班级=计科1班 且 (姓名含张 或 学号含2023)
rows = await Student.filter(
    Q(clazz="计科1班") & (Q(name__contains="张") | Q(no__contains="2023"))
)

# 取反
rows = await Student.filter(~Q(clazz="计科1班"))
```

- 多个 `filter()` 之间是 **AND**；`Q` 才能表达 OR/NOT；
- `Q` 可以嵌套、可以取反，等价于 SQL 的括号优先级；
- 性能上 `OR` 常常导致索引失效，必要时拆成两次查询在内存合并（或用 `UNION`）。

### 9.3 `exclude`：反向过滤

```python
await Student.exclude(clazz="计科1班")        # WHERE NOT (clazz = ...)
await Student.exclude(name__contains="测试")   # WHERE NOT (name LIKE ...)
```

等价于 `filter(~Q(...))`，可读性更好。

### 9.4 只取需要的列：`values` / `values_list` / `only`

```python
# 返回 list[dict]（不构造模型，最轻）
rows = await Student.filter(clazz="计科1班").values("id", "name")
# [{"id": 1, "name": "张三"}, ...]

# 返回 list[tuple]；flat=True 时返回 list[标量]
ids = await Student.all().values_list("id", flat=True)
# [1, 2, 3, ...]

# 返回模型实例，但只 SELECT 这几列（其余字段惰性，误访问会 AttributeError）
partial = await Student.all().only("id", "name")
```

| 方法 | 返回 | 内存 | 适用 |
|---|---|---|---|
| `all()` / `filter()` | 模型实例 | 大 | 业务逻辑 |
| `only(...)` | 模型实例（部分列） | 中 | 列表页只展示几列 |
| `values(...)` | `list[dict]` | 小 | 报表/JSON 直出 |
| `values_list(...)` | `list[tuple]` | 最小 | 导出、只要 ID 集合 |

### 9.5 排序与分页（3 种方案）

```python
# ① 经典 offset/limit（支持跳页，深翻页慢）
rows = await Student.filter(...).order_by("-id").offset((page - 1) * size).limit(size)
total = await Student.filter(...).count()

# ② 切片语法（语义等价，可读性更好）
rows = await Student.filter(...).order_by("-id")[(page - 1) * size: page * size]

# ③ keyset / 游标（深分页最优，但只能"下一页"）
rows = await Student.filter(id__lt=last_id).order_by("-id").limit(size)
```

| 方案 | 跳页 | 深度性能 | 适用 |
|---|---|---|---|
| offset/limit | ✅ | 差（`OFFSET 100000` 要扫 10 万行） | 后台管理页 |
| 切片 | ✅ | 同上 | 同上 |
| keyset | ❌ | 好（走索引定位） | 信息流/无限滚动 |

**分页三件套纪律**：
1. 必须 `order_by`（否则翻页重复/漏行）；
2. `count()` 要用**没加分页条件**的 QuerySet（否则 total 被 limit 截断）；
3. 参数 `page >= 1`、`1 <= size <= 100`（否则负 OFFSET → SQL 语法错 500）。

### 9.6 计数、存在、去重

```python
n = await Student.filter(clazz="计科1班").count()      # SELECT COUNT(*)
ok = await Student.filter(no="20231001").exists()      # SELECT 1 ... LIMIT 1（更省）
clazzes = await Student.all().distinct().values_list("clazz", flat=True)   # SELECT DISTINCT
```

- `count()` 在 InnoDB 上要扫（或用二级索引），大表要缓存或改用"多取一条判断有没有下一页"；
- 只判断"有没有"永远用 `exists()`，别 `count() > 0`。

### 9.7 聚合与分组

```python
from tortoise.functions import Count, Sum, Avg, Max, Min

# 每个班多少人（GROUP BY）
rows = await (
    Student.annotate(cnt=Count("id"))
    .group_by("clazz")
    .values("clazz", "cnt")
)
# [{"clazz": "计科1班", "cnt": 3}, ...]

# 全院平均分/最高分（可多个聚合）
rows = await Student.annotate(avg=Avg("score"), top=Max("score")).group_by("clazz").values(...)

# 不分组的总数（聚合不 group_by）
total = await Student.annotate(cnt=Count("id")).values("cnt")
```

对应 SQL：

```sql
SELECT `clazz`, COUNT(`id`) AS `cnt` FROM `student` GROUP BY `clazz`
```

### 9.8 看执行计划：`explain()`

```python
print(await Student.filter(clazz="计科1班").order_by("-id").limit(10).explain())
```

- MySQL 下执行 `EXPLAIN FORMAT=JSON`，返回 JSON 文本（`MySQLExecutor.EXPLAIN_PREFIX`）；
- 重点看：`type`（ALL=全表扫，最差）、`key`（用了哪个索引）、`rows`（预估扫描行数）、`Extra`（Using filesort / Using temporary）；
- 任何一个列表接口上线前都应该 `explain` 一次。

### 9.9 验收

- 能写出"姓名 OR 学号"的模糊搜索（Q）；
- 分页接口 total 正确、深翻页知道缺点；
- 能解释为什么 `contains` 用不上索引；
- 会看 `EXPLAIN` 的 `type` / `key` / `rows`。

---

## 10. 第 9 步：关系建模（FK / O2O / M2M 与 N+1）

> 真实项目不可能只有一张表。这一章把 `student` 扩展成"学院-学生-课程"三张表，
> 讲清楚 ORM 最难的部分：**关系怎么建、怎么查、怎么不慢**。

### 10.1 一对多（ForeignKey）：学生属于学院

```python
class College(Model):
    id = fields.IntField(primary_key=True)
    name = fields.CharField(max_length=50, unique=True)

    class Meta:
        table = "college"


class Student(Model):
    id = fields.IntField(primary_key=True)
    no = fields.CharField(max_length=20, unique=True)
    name = fields.CharField(max_length=50)
    # 外键：实际列名是 college_id
    college = fields.ForeignKeyField(
        "models.College",
        related_name="students",      # 反向属性名：college.students
        on_delete=fields.CASCADE,     # 学院删了，学生怎么办
        null=True,                    # 允许"还没分学院"
    )

    class Meta:
        table = "student"
```

生成的列与约束：

```sql
ALTER TABLE `student`
  ADD COLUMN `college_id` INT NULL,
  ADD CONSTRAINT `fk_student_college_id` FOREIGN KEY (`college_id`)
    REFERENCES `college` (`id`) ON DELETE CASCADE;
```

**`on_delete` 的 5 个值**（和 SQL 一一对应，选错的代价是数据事故）：

| 值 | SQL | 含义 | 什么时候用 |
|---|---|---|---|
| `fields.CASCADE` | `ON DELETE CASCADE` | 删父删子 | 子数据离开父数据无意义（订单明细） |
| `fields.RESTRICT` | `ON DELETE RESTRICT` | 有子记录就拒绝删父 | **财务/主数据，推荐默认** |
| `fields.SET_NULL` | `ON DELETE SET NULL` | 子记录外键置空 | 弱关系（学生-社团）；**必须 `null=True`** |
| `fields.SET_DEFAULT` | `ON DELETE SET DEFAULT` | 置为默认值 | 有"未知/其他"兜底记录 |
| `fields.NO_ACTION` | `ON DELETE NO ACTION` | 交给数据库 | 极少用（行为依赖库） |

**`related_name`**：

- `related_name="students"` → `await college.students.all()`；
- `related_name=False` → 不生成反向属性（不想暴露反向查询时）；
- 不写 `related_name` → Tortoise 生成默认名（如 `student_set` 之类，容易记不住，建议显式写）。

### 10.2 一对一（OneToOne）：学生 ↔ 档案

```python
class StudentProfile(Model):
    id = fields.IntField(primary_key=True)
    student = fields.OneToOneField("models.Student", related_name="profile", on_delete=fields.CASCADE)
    id_card = fields.CharField(max_length=18, unique=True)
    address = fields.TextField(null=True)
```

- 列上会加 **UNIQUE** 约束（一个学生只能有一条档案）；
- 反向：`await student.profile`（不存在时小心 `DoesNotExist`，用 `get_or_none` 思路或 `try`）。

### 10.3 多对多（ManyToMany）：学生 ↔ 课程

```python
class Course(Model):
    id = fields.IntField(primary_key=True)
    name = fields.CharField(max_length=50)
    students = fields.ManyToManyField("models.Student", related_name="courses")


# 中间表由 Tortoise 自动创建（默认名为 course_students 这类）
course = await Course.get(name="数据库原理")
await course.students.add(stu)          # 选课
await course.students.remove(stu)       # 退课
await course.students.clear()           # 全退
print(await stu.courses.all())          # 反向：这个学生选了哪些课
```

- 中间表不映射成模型类（除非需要额外字段：那就用 `through` 自定义中间模型）；
- M2M 的 `.add()` 会隐式 `save()` 两个对象（未保存对象会报错）；
- 中间表数据量大时，注意 `add` 是"查重 + 插入"，批量选课要用 `bulk_create` 中间表或原生 SQL。

### 10.4 三种查询方式与 N+1 问题

**场景：列表页要显示"学生 + 学院名"**

```python
# ❌ N+1：1 条查学生 + N 条查学院
students = await Student.all()
for stu in students:
    college = await stu.college        # 每个学生一次 SQL！
    print(stu.name, college.name)
```

```python
# ✅ 方案 1：JOIN 一次查完（正向 FK/O2O）
students = await Student.all().select_related("college")
for stu in students:
    print(stu.name, stu.college.name)   # 内存访问，无 SQL
```

```sql
SELECT `student`.*, `college`.*
FROM `student` LEFT JOIN `college` ON `student`.`college_id` = `college`.`id`
```

```python
# ✅ 方案 2：分两次查（预取，适合反向/M2M）
colleges = await College.all().prefetch_related("students")
for c in colleges:
    print(c.name, [s.name for s in c.students])   # 2 条 SQL 总额
```

```python
# ✅ 方案 3：对已拿到的实例补取
stu = await Student.get(id=1)
await stu.fetch_related("college")     # 之后 stu.college.name 直接可用
```

**`select_related` vs `prefetch_related`：**

| | `select_related` | `prefetch_related` |
|---|---|---|
| SQL | 1 条，`JOIN` | 2 条（主查询 + 关联查询） |
| 适用关系 | 正向 FK / O2O | 正向 FK、反向 FK、M2M 都行 |
| 数据量 | JOIN 后行数会膨胀 | 各查各的，无膨胀 |
| 支持过滤关联 | 有限 | ✅ 可以用 `Prefetch("students", queryset=Student.filter(...))` |
| N+1 | 解决 | 解决 |

**为什么 N+1 是头号性能杀手**：21 个学生就是 22 条 SQL；1000 个学生就是 1001 条。
异步场景下更糟：每条 SQL 都要借连接、等网络往返，延迟线性叠加。
**任何"列表 + 关联对象"都要检查是不是 N+1。**

### 10.5 写关系数据

```python
# 方式 1：先拿对象再赋值（最直观）
college = await College.get(name="计算机学院")
stu.college = college
await stu.save()                              # 全字段更新；或 save(update_fields=["college"])

# 方式 2：直接写外键列（省一次查询；注意 update_fields 要用列名 college_id）
stu.college_id = college.id
await stu.save(update_fields=["college_id"])

# 方式 3：一条 SQL 直接改（已实测可行，不需要先取对象）
await Student.filter(id=stu.id).update(college_id=college.id)
await Student.filter(id=stu.id).update(college=college)   # 传对象也行

# 关系字段的过滤（跨表）
rows = await Student.filter(college__name="计算机学院")          # JOIN
rows = await Student.filter(college_id=college.id)              # 不用 JOIN，更快
```

**规则**：跨表条件（`college__name`）会 JOIN，能不用就不用；已知 id 时用 `college_id` 直接过滤。

### 10.6 关系与事务

一次操作改多张表（转学院 + 记日志）必须包事务：

```python
from tortoise.transactions import in_transaction

async with in_transaction() as conn:
    await Student.filter(id=1).update(college_id=new_college.id)
    await TransferLog.create(student_id=1, from_college=old_id, to_college=new_college.id)
    # 任何一步抛异常 → 整个块回滚
```

### 10.7 验收

- `SHOW CREATE TABLE student;` 能看到 `college_id` 和 FK 约束；
- 能写出三种查询（JOIN、反向、预取），并用 `.sql()` 核对 SQL 条数；
- 能用"1 条 vs N+1 条"解释 `select_related` 的收益；
- 能说清 `CASCADE` 和 `RESTRICT` 的取舍。

---

## 11. 第 10 步：事务与并发（单条 SQL 之外的正确性）

### 11.1 什么时候必须用事务

**一次业务操作涉及多条写 SQL，就必须原子。** 例如：

- 学生转学院 + 写转院日志；
- 扣库存 + 生成订单；
- 批量导入：要么全成功，要么全失败。

单条 SQL 本身是原子的（`autocommit=True`），不需要事务。

### 11.2 两种写法

```python
from tortoise.transactions import in_transaction, atomic

# 写法 1：手动上下文（最常用，能拿到 conn 指定连接）
async with in_transaction() as conn:
    await Student.filter(id=1).update(college_id=2)
    await TransferLog.create(student_id=1, from_college=1, to_college=2)

# 写法 2：装饰器
@atomic()
async def transfer(student_id: int, to_college: int):
    await Student.filter(id=student_id).update(college_id=to_college)
    await TransferLog.create(...)
```

- 块内抛任何异常 → 自动 `ROLLBACK`；
- 正常退出 → 自动 `COMMIT`；
- 事务持有**一条连接**，块内所有 ORM 操作默认复用这条连接（`using_db(conn)` 可显式指定）。

### 11.3 嵌套与保存点

```python
async with in_transaction() as conn:
    await Student.create(no="A")
    try:
        async with in_transaction() as inner:      # 嵌套 → SAVEPOINT
            await Student.create(no="B")
            raise ValueError
    except ValueError:
        pass          # 只回滚 B，A 保留
```

原理：外层是真正的 `BEGIN`，内层是 `SAVEPOINT`（`tortoise/transactions.py`）。

### 11.4 行锁：`select_for_update`

**场景**：两个人同时点"抢课"，必须保证名额不会超卖。

```python
async with in_transaction() as conn:
    course = await Course.select_for_update().get(id=1)   # SELECT ... FOR UPDATE，锁行
    if course.left <= 0:
        raise HTTPException(409, "已满")
    await Course.filter(id=1).update(left=F("left") - 1)
```

- 必须在事务里用（否则锁立即释放，等于没锁）；
- 锁到事务结束；行锁的等待受 `innodb_lock_wait_timeout` 限制（默认 50s）；
- 高并发下"锁行"会排队，能不用就不用——**计数类场景优先 `F` 表达式 + 条件更新**：

```python
# 更优：条件更新一条 SQL 解决"扣减且不为负"
updated = await Course.filter(id=1, left__gt=0).update(left=F("left") - 1)
if updated == 0:
    raise HTTPException(409, "已满")
```

### 11.5 并发下的"唯一性"：唯索引 + 捕获异常

```python
from tortoise.exceptions import IntegrityError

try:
    await Student.create(no="20231001", name="张三")
except IntegrityError:
    raise HTTPException(status_code=409, detail="学号已存在")
```

- 前提：`no` 上有 `UNIQUE` 索引（或 `unique=True`）；
- `get_or_none` 判重是 **check-then-insert**，并发下两个请求可能都"查不到"——数据库唯一约束才是最终防线；
- 捕获 `IntegrityError` 前要知道它可能是别的约束（外键、非空），`detail` 里带原始信息时注意别泄露。

### 11.6 死锁与锁等待

| 错误码 | 含义 | 处理 |
|---|---|---|
| `1213 Deadlock found` | 死锁（InnoDB 主动回滚一方） | 捕获后**重试**整个事务（有次数上限） |
| `1205 Lock wait timeout` | 等锁超时 | 检查慢事务、缩短事务、加索引减少锁范围 |
| `1062 Duplicate entry` | 唯一键冲突 | 转 409，不要重试 |

**减少死锁的三条**：

1. 事务里**按固定顺序**访问表/行（比如永远先改 student 再改 log）；
2. 事务尽量短（别在事务里做网络请求/发消息）；
3. 更新条件走索引（否则会锁更多行）。

### 11.7 事务与连接池

- 事务全程占用 1 条连接；`maxsize=10` 时，10 个并发长事务就把池占满，其他请求全部排队；
- 长事务还会拖长 `MVCC` 版本链、阻塞 DDL（加字段会被等锁）；
- 经验：**事务里不做 I/O（HTTP/OSS/短信）、不 sleep、不循环查大量数据**。

### 11.8 验收

- 能写一个"转账/转院"事务，并故意抛异常验证回滚；
- 能解释 `select_for_update` 必须在事务内；
- 知道"并发计数"优先用 `F`，其次条件更新，最后才是行锁；
- 能给出一份"死锁重试"的伪代码。

---

## 12. 第 11 步：接入 FastAPI（分层与契约）

### 12.1 推荐目录结构

```
app/
├── main.py            # 创建 app、lifespan、注册路由、异常处理
├── settings.py        # TORTOISE_ORM
├── models.py          # Tortoise 模型（数据层）
├── schemas.py         # Pydantic 请求/响应模型（契约层）
├── services/
│   └── student.py     # 业务逻辑（事务、规则），只依赖 models
└── routers/
    └── student.py     # HTTP 层（参数校验、调用 service、返回响应）
```

三层职责一句话：

| 层 | 该做什么 | 不该做什么 |
|---|---|---|
| router | 解析/校验 HTTP、调 service、映射异常 | 不写 SQL/业务规则 |
| service | 业务流程、事务、组合多个 ORM 操作 | 不关心 HTTP 状态码 |
| models | 表结构、查询、约束 | 不写业务流程 |

### 12.2 请求/响应模型（Pydantic v2）

```python
# schemas.py
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class StudentCreate(BaseModel):
    no: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=50)
    clazz: Optional[str] = Field(default=None, max_length=50)
    phone: Optional[str] = Field(default=None, pattern=r"^1\d{10}$")


class StudentUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=50)
    clazz: Optional[str] = Field(default=None, max_length=50)
    phone: Optional[str] = Field(default=None, pattern=r"^1\d{10}$")


class StudentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)   # ← 允许直接吃 ORM 对象

    id: int
    no: str
    name: str
    clazz: Optional[str] = None
    phone: Optional[str] = None


class Page(BaseModel):
    list: list[StudentOut]
    total: int
```

**`from_attributes=True` 是从 ORM 到响应的钥匙**：有了它，`StudentOut.model_validate(stu)` 才能读对象属性。

### 12.3 service 层（业务 + 事务 + 异常语义）

```python
# services/student.py
from tortoise.exceptions import IntegrityError
from models import Student
from schemas import StudentCreate, StudentUpdate


class DuplicateError(Exception): ...
class NotFoundError(Exception): ...


async def create_student(payload: StudentCreate) -> Student:
    try:
        return await Student.create(**payload.model_dump(exclude_unset=True))
    except IntegrityError:
        raise DuplicateError("学号已存在")


async def update_student(stu_id: int, payload: StudentUpdate) -> Student:
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise ValueError("没有需要更新的字段")
    affected = await Student.filter(id=stu_id).update(**data)
    if affected == 0:
        raise NotFoundError(f"学生 {stu_id} 不存在")
    return await Student.get(id=stu_id)      # 回查拿最新值
```

> 注意：`update()` 返回行数、不返回对象；如果接口需要返回完整对象，必须回查一次（或改成 `get` + `save`，看是否需要原子性）。

### 12.4 router 层（校验 → 调 service → 映射异常）

```python
# routers/student.py
from fastapi import APIRouter, HTTPException, Query
from schemas import Page, StudentCreate, StudentOut, StudentUpdate
from services import student as svc

router = APIRouter(prefix="/student", tags=["学生管理"])


@router.get("/selectPage", response_model=Page)
async def select_page(
    name: str = "",
    no: str = "",
    pageNum: int = Query(1, ge=1),
    pageSize: int = Query(10, ge=1, le=100),
):
    q = Student.filter(name__contains=name).filter(no__contains=no)   # 基础条件
    rows = await q.order_by("-id").offset((pageNum - 1) * pageSize).limit(pageSize)
    total = await q.count()                                           # 不带分页条件
    return {"list": rows, "total": total}                             # response_model 负责序列化


@router.post("", response_model=StudentOut, status_code=201)
async def create(payload: StudentCreate):
    try:
        return await svc.create_student(payload)
    except svc.DuplicateError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.put("/{stu_id}", response_model=StudentOut)
async def update(stu_id: int, payload: StudentUpdate):
    try:
        return await svc.update_student(stu_id, payload)
    except svc.NotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
```

### 12.5 全局异常映射（别让 500 裸奔）

```python
# main.py
import logging
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from tortoise.exceptions import DoesNotExist, IntegrityError, OperationalError
from tortoise.contrib.fastapi import tortoise_exception_handlers

app = FastAPI(exception_handlers=tortoise_exception_handlers())

logger = logging.getLogger("app")


@app.exception_handler(OperationalError)
async def db_operational_error(request: Request, exc: OperationalError):
    logger.exception("DB operational error: %s", exc)
    return JSONResponse(status_code=503, content={"detail": "数据库暂时不可用"})
```

| 异常 | 状态码 | 说明 |
|---|---|---|
| `DoesNotExist` | 404 | 全局处理器自动映射 |
| `IntegrityError` | 409/422 | 唯一键/外键冲突 |
| `OperationalError` | 503 | 连不上/超时/SQL 语法 |
| `ValidationError`（Pydantic） | 422 | FastAPI 自动 |
| 未捕获异常 | 500 | 一定要记日志，响应别带堆栈 |

### 12.6 依赖注入能做什么（ORM 场景）

Tortoise 的"会话"是全局连接池，不需要像 SQLAlchemy 那样注入 `Session`。但仍可用 `Depends` 做：

```python
from fastapi import Depends, Header, HTTPException


async def get_current_user(x_token: str = Header(...)):
    if x_token != "secret":
        raise HTTPException(401, "未登录")
    return {"id": 1}


@router.get("/me")
async def me(user=Depends(get_current_user)):
    ...
```

以及分页参数、数据库路由（读写分离选择连接）都可以做成依赖。

### 12.7 验收

- `/docs` 里能看到请求/响应 schema；
- 学号重复返回 409（不是 200 null）；
- 参数非法返回 422，缺资源返回 404；
- 数据库挂了返回 503 而不是裸 500；
- 响应里不出现模型新增的敏感字段。

---

## 13. 第 12 步：调试与排错（把"玄学"变成"看证据"）

### 13.1 三件工具

```python
# 1) 看 SQL（不执行）
print(Student.filter(clazz="计科1班").order_by("-id").limit(10).sql())
print(Student.filter(name__contains="张").sql(params_inline=True))   # 值内联，肉眼可读

# 2) 看执行计划
print(await Student.filter(clazz="计科1班").limit(10).explain())

# 3) 看运行日志（启动时在 main.py 顶部加）
import logging
logging.basicConfig(level=logging.DEBUG)
# tortoise.db_client → SQL + 参数；aiomysql → echo=True 时的语句
```

### 13.2 Tortoise 异常类型

| 异常 | 含义 | 常见触发 |
|---|---|---|
| `ConfigurationError` | 配置错 | engine 写错、apps 缺 models、`SET_NULL` 没配 `null=True` |
| `FieldError` | 字段名/类型错 | `filter(nmae=...)` 拼错、update 主键 |
| `IntegrityError` | 约束冲突 | 唯一键、外键、非空 |
| `OperationalError` | 驱动/数据库层错 | 连不上、SQL 语法、超时 |
| `DoesNotExist` | `get()` 没查到 | 用 `get_or_none` 可避免 |
| `MultipleObjectsReturned` | `get()/get_or_none()` 查到多条 | 字段不唯一 |
| `ValidationError` | 字段校验失败 | 超长、格式错（`validators`） |
| `DBConnectionError` | 连不上数据库 | MySQL 没起、账号密码错 |

### 13.3 MySQL 错误码速查

| 错误码 | 消息关键字 | 原因 | 处理 |
|---|---|---|---|
| 1045 | Access denied | 账号/密码/授权 host 不对 | 检查 user@host 授权 |
| 1049 | Unknown database | 库不存在 | `CREATE DATABASE` |
| 1146 | Table doesn't exist | 没建表/库选错 | 跑迁移或建表 SQL |
| 1054 | Unknown column | 模型与表结构不一致 | 对齐字段或做迁移 |
| 1062 | Duplicate entry | 唯一键冲突 | 业务转 409 |
| 1064 | SQL syntax error | 典型：负 OFFSET | 参数校验 |
| 1213 | Deadlock | 死锁 | 重试事务 |
| 1205 | Lock wait timeout | 锁等待超时 | 缩事务/加索引 |
| 2006 | MySQL server has gone away | 连接被掐断（`wait_timeout`） | 配 `pool_recycle` |
| 2013 | Lost connection during query | 网络/超时 | 查网络与慢 SQL |
| 1040 | Too many connections | 连接数打满 | 降池大小/加 `max_connections` |

### 13.4 五个高频现象 → 排查路径

| 现象 | 先看什么 | 大概率原因 |
|---|---|---|
| 启动成功，第一个请求 500 | 日志里 `Can't connect to MySQL server` | 懒连接，库没起/密码错（第 7 章） |
| 接口突然全 500 | MySQL `SHOW PROCESSLIST`、连接数 | 连接池耗尽/慢查询把连接占满 |
| 列表返回 200 但数据是旧的 | 是否命中缓存、是否走从库 | 主从延迟/缓存未失效 |
| 某接口 CPU 高、DB QPS 高 | `.sql()` + `explain()` | N+1（第 10 章）或全表扫 |
| 中文乱码 | 库/表/连接三处字符集 | 任一处不是 `utf8mb4` |

### 13.5 连接池排查

```sql
SHOW STATUS LIKE 'Threads_connected';    -- 当前连接数
SHOW VARIABLES LIKE 'max_connections';   -- 上限
SHOW VARIABLES LIKE 'wait_timeout';      -- 空闲连接被服务端掐断的秒数
SHOW PROCESSLIST;                        -- 谁在连、在跑什么
```

- 应用侧连接数 ≈ 实例数 × `maxsize`；超过 `max_connections` 就 1040；
- `wait_timeout`（默认 8 小时，云库常 60s~300s）小于应用空闲时间 → 拿到死连接 → 2006；
  解决：`pool_recycle` 设得比 `wait_timeout` 小。

### 13.6 验收

- 任意接口能在 30 秒内打印出它的 SQL 和 EXPLAIN；
- 能根据错误码定位到"库/表/字段/约束/连接"哪一层；
- 遇到 500 先看日志和 `PROCESSLIST`，而不是先改代码。

---

## 14. 第 13 步：测试（别拿生产库练手）

### 14.1 测试用 SQLite 内存库

```python
# tests/conftest.py
import pytest
import pytest_asyncio
from tortoise import Tortoise, connections

TEST_ORM = {
    "connections": {
        "default": {
            "engine": "tortoise.backends.sqlite",
            "credentials": {"file_path": ":memory:"},  # 内存库，进程退出即消失
            # ⚠️ Tortoise 0.25 的键名是 file_path；老教程里的 "file" 会报
            #    TypeError: SqliteClient.__init__() missing 1 required positional argument: 'file_path'
        }
    },
    "apps": {"models": {"models": ["models"], "default_connection": "default"}},
    "use_tz": True,
    "timezone": "Asia/Shanghai",
}


@pytest_asyncio.fixture(autouse=True)
async def db():
    await Tortoise.init(config=TEST_ORM)
    await Tortoise.generate_schemas()      # 按模型建表（Sqlite 内存库必做）
    yield
    await connections.close_all()          # 关库 = 清空内存库
```

### 14.2 写一个 service 测试

```python
import pytest
from services.student import create_student, DuplicateError
from schemas import StudentCreate


@pytest.mark.asyncio
async def test_create_student():
    stu = await create_student(StudentCreate(no="20230001", name="张三"))
    assert stu.id is not None
    assert stu.no == "20230001"


@pytest.mark.asyncio
async def test_duplicate_no():
    await create_student(StudentCreate(no="20230001", name="张三"))
    with pytest.raises(DuplicateError):
        await create_student(StudentCreate(no="20230001", name="李四"))
```

> `pytest-asyncio` 需要配置模式，二选一：
> ```toml
> # pyproject.toml
> [tool.pytest.ini_options]
> asyncio_mode = "auto"
> ```
> 或给每个测试加 `@pytest.mark.asyncio`。

### 14.3 接口测试（httpx + ASGITransport）

```python
import httpx
import pytest
from main import app


@pytest.mark.asyncio
async def test_select_page():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/student/selectPage?pageNum=1&pageSize=5")
    assert resp.status_code == 200
    assert "list" in resp.json() and "total" in resp.json()
```

- 不启真实服务器、不占端口；
- `base_url` 要写，否则 httpx 不认；
- 注意 lifespan：`ASGITransport` **不会**触发 lifespan，测试里要自己 `Tortoise.init`（上面的 fixture 已做）。

### 14.4 测试隔离的两种做法

| 做法 | 优点 | 缺点 |
|---|---|---|
| 每个测试重建库（内存 SQLite） | 干净、简单 | 慢（表多时） |
| 事务回滚（每个测试包一层事务） | 快 | 需要统一注入同一连接，写法复杂 |

小项目用前者；大项目用"每个测试 session 建一次库 + 每个用例清表"的折中。

### 14.5 验收

- `pytest` 全绿，且**不连**你本机的 MySQL（配置指向 sqlite 内存）；
- 至少覆盖：创建成功、重复学号 409、分页 total、参数非法 422；
- CI 里能跑（不依赖本地数据库）。

---

## 15. 第 14 步：性能与生产化

### 15.1 索引策略

| 场景 | 索引 | 说明 |
|---|---|---|
| 唯一业务键（学号） | `UNIQUE(no)` | 防重 + 加速等值查询 |
| 高频过滤（班级） | `INDEX(clazz)` | 低基数字段收益有限，可考虑组合 |
| 列表默认排序 | `INDEX(id)`（主键天然） | `ORDER BY id DESC` 走主键 |
| 组合条件 | `INDEX(clazz, id)` | 最左前缀原则 |
| 前缀搜索 | 函数索引（8.0.13+） | `contains`/`startswith` 的 CAST 会挡索引 |

**索引不是越多越好**：每个索引都会拖慢写入、占空间；写多读少的表要克制。

### 15.2 查询优化 checklist（上线前必过）

1. 列表接口有没有 `limit`？（禁止无界查询）
2. 有没有 N+1？（列表 + 关联对象必查）
3. `count()` 和 `list` 用的是同一套条件吗？（total 对不对）
4. `explain()` 里 `type` 是不是 `ALL`？`rows` 多大？
5. 有没有 `SELECT *` 但只用 2 列？（用 `only/values`）
6. 深分页是否超过 1 万页？（考虑 keyset）
7. 事务里有没有非数据库操作？
8. 批量写是否用了 `bulk_create/bulk_update`？

### 15.3 批量操作

```python
await Student.bulk_create([...], batch_size=200)
await Student.bulk_update([...], fields=["score"], batch_size=200)
```

- 单条 SQL 插入多行（受 `max_allowed_packet` 限制，`batch_size` 别太大）；
- `bulk_create` 不回填自增 id；
- 大批量导入（百万级）考虑 `LOAD DATA` 或分批 + 关索引。

### 15.4 连接池与部署

- `maxsize` 按 4.3 的公式估算；
- worker 数 × maxsize ≤ MySQL `max_connections` 的 70%；
- 云数据库通常有连接数上限，别把 worker 开太多；
- 配 `pool_recycle`（小于 `wait_timeout`）防死连接；
- 压测工具：`hey` / `wrk` / `locust`，先测单接口再测混合。

### 15.5 慢查询

```sql
SET GLOBAL slow_query_log = 'ON';
SET GLOBAL long_query_time = 0.2;
SHOW VARIABLES LIKE 'slow_query_log_file';
```

用 `mysqldumpslow`/pt-query-digest 分析，重点看：全表扫、filesort、临时表、N+1 造成的重复 SQL。

### 15.6 时区与时间字段

- 统一用 `use_tz=True` + aware datetime；
- 存储建议 UTC（或统一 +08:00，但别混）；
- API 输出用 ISO 8601 带时区（`2026-01-07T16:48:23+08:00`），前端自己转；
- `auto_now_add`/`auto_now` 是**应用层**时间，不是数据库时间（多实例时钟要同步 NTP）。

### 15.7 上线纪律

| 项 | 要求 |
|---|---|
| 迁移 | 只走 `aerich upgrade`，上线前在预发跑通 |
| 备份 | 迁移前全量备份（或至少 binlog 可回放） |
| 灰度 | 先加列/加索引（向后兼容），再发代码，最后删旧列 |
| 回滚 | 迁移提供 downgrade；代码可回退版本 |
| 监控 | 慢查询、连接数、错误率、P99 延迟 |
| 权限 | 业务账号只有 DML 权限，DDL 单独账号 |

### 15.8 验收

- 列表接口在 10 万行数据下 `explain` 不是 `ALL`；
- 压测下连接数稳定、无 1040/2006；
- 有慢查询日志和监控面板；
- 迁移流程在预发演练过一次。

---

## 16. 一键复刻清单（从空目录到能跑）

### 16.1 目录

```
app/
├── settings.py
├── models.py
├── schemas.py
├── services/__init__.py
├── services/student.py
├── routers/__init__.py
├── routers/student.py
├── main.py
├── requirements.txt
└── migrations/          # aerich init 后生成
```

### 16.2 六个文件（可直接照抄）

**① `settings.py`** —— 见第 4 章。

**② `models.py`**

```python
from tortoise import fields
from tortoise.models import Model


class Student(Model):
    id = fields.IntField(primary_key=True)
    no = fields.CharField(max_length=20, unique=True)
    name = fields.CharField(max_length=50)
    clazz = fields.CharField(max_length=50, null=True, db_index=True)
    phone = fields.CharField(max_length=20, null=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "student"
        ordering = ["-id"]
```

**③ `schemas.py`** —— 见 12.2。

**④ `services/student.py`** —— 见 12.3。

**⑤ `routers/student.py`** —— 见 12.4。

**⑥ `main.py`**

```python
import logging

from fastapi import FastAPI
from tortoise.contrib.fastapi import register_tortoise

from settings import TORTOISE_ORM
from routers import student

logging.basicConfig(level=logging.INFO)

app = FastAPI(title="学生管理", version="1.0.0")
app.include_router(student.router)

register_tortoise(app, config=TORTOISE_ORM, add_exception_handlers=False)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", reload=True, port=9090)
```

### 16.3 命令序列

```powershell
# 1) 建库
mysql -uroot -p -e "CREATE DATABASE IF NOT EXISTS fastapi_vue3 CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"

# 2) 依赖
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt

# 3) 迁移（推荐）
.\.venv\Scripts\aerich init -t settings.TORTOISE_ORM
.\.venv\Scripts\aerich init-db
# 以后每次改模型：aerich migrate --name xxx && aerich upgrade

# 4) 启动
.\.venv\Scripts\python main.py
# http://127.0.0.1:9090/docs
```

### 16.4 验收清单（打勾才算走完流程）

- [ ] 库/表已建，字符集 utf8mb4
- [ ] `aerich init-db` 成功，`student` 表存在
- [ ] 启动无报错，`/docs` 能打开
- [ ] 新增：成功返回 201 + 对象；重复学号返回 409
- [ ] 分页：`total` 正确、`pageNum=0` 返回 422
- [ ] 更新：不存在返回 404；空更新返回 400
- [ ] 删除：不存在返回 200 + 0
- [ ] 全部接口 `explain()` 不是 `ALL`
- [ ] `pytest` 全绿（SQLite 内存库）
- [ ] 异常时返回 404/409/422/503，而不是裸 500

---

## 17. 20 条 ORM 使用纪律（反模式清单）

| # | ❌ 反模式 | ✅ 正确做法 |
|---|---|---|
| 1 | 忘记 `await` | 看到 `Student.xxx()` 先想"它是不是 Awaitable" |
| 2 | `filter()` 后不 `limit` 就返回列表 | 列表接口必须有分页上限 |
| 3 | 循环里 `await` 查关联对象（N+1） | `select_related` / `prefetch_related` |
| 4 | `count()` 用了加分页条件的 QuerySet | 基础条件与分页条件分开写 |
| 5 | 并发"查重再插入" | 唯一索引 + 捕获 `IntegrityError` |
| 6 | 读出来 `+1` 再 `save` 计数 | `update(x=F("x") + 1)` |
| 7 | 用 `save()` 全字段更新 | `save(update_fields=[...])` |
| 8 | 想返回更新后的对象却只拿到行数 | 回查一次或改 `get`+`save` |
| 9 | 在事务里发 HTTP/发短信/睡等 | 事务外做副作用 |
| 10 | 长事务 + 循环查大量数据 | 分批处理，缩短事务 |
| 11 | 用 `float` 存金额 | `DecimalField` |
| 12 | 用 `int` 存手机号/学号 | `CharField`（保留前导零/格式） |
| 13 | 用模型对象当 API 响应 | 定义 `response_model`/`Out` 模型 |
| 14 | 模型字段与表结构手工漂移 | 统一用迁移（Aerich） |
| 15 | 测试连生产/开发库 | SQLite 内存库 + fixture |
| 16 | `SELECT *` 但只用 2 列 | `only()` / `values()` |
| 17 | 深分页 `OFFSET 100000` | keyset 分页 |
| 18 | 无索引的 `LIKE '%x%'` 高频查询 | 全文索引/搜索引擎/加索引方案 |
| 19 | 数据库默认值指望 ORM 插入时生效 | 模型里写 `default=` |
| 20 | 把连接池当"无限并发" | 按公式估算 + 压测验证 |

---

## 18. 10 个递进练习（每个都有验收标准）

| # | 练习 | 用到 | 验收标准 |
|---|---|---|---|
| 1 | 给 `student` 加 `created_at`，用迁移加列 | 第 5、6 章 | `SHOW CREATE TABLE` 有该列；旧数据不报错 |
| 2 | 给 `no` 加唯一索引，让重复新增返回 409 | 第 11 章 | 并发压测不出现重复学号 |
| 3 | 搜索支持"姓名 OR 学号" | 第 9.2 | `Q` 实现；SQL 里有 OR |
| 4 | 统计"每个班多少人" | 第 9.7 | 返回 `[{clazz, cnt}]`，SQL 有 GROUP BY |
| 5 | 新建 `college` 表 + FK，列表返回学院名 | 第 10 章 | 只有 1 条 SQL（无 N+1） |
| 6 | 实现软删除 | 第 8.5 | 删除后查询不到、库里数据还在 |
| 7 | 事务实现"转学院 + 写日志" | 第 11.2 | 中途抛异常后两张表都没变 |
| 8 | 用 `F` 实现"积分 +10" | 第 8.4 | 并发 100 次后总数正好 +1000 |
| 9 | 把分页改成 keyset 并对比 EXPLAIN | 第 9.5 | 第 1000 页耗时与第 1 页相当 |
| 10 | 用 SQLite 内存库写 3 个接口测试 | 第 14 章 | `pytest` 全绿且不连 MySQL |

做完这 10 个，你就真正"走完"了 ORM 全流程，而不只是读懂别人的代码。

---

## 19. 概念对照：Tortoise ↔ Django ORM ↔ SQLAlchemy ↔ SQL

| 概念 | Tortoise | Django ORM | SQLAlchemy | 原生 SQL |
|---|---|---|---|---|
| 定义表 | `class Student(Model)` | `class Student(models.Model)` | `class Student(Base)` | `CREATE TABLE` |
| 字段 | `fields.CharField(max_length=50)` | `models.CharField(max_length=50)` | `Column(String(50))` | `VARCHAR(50)` |
| 查询 | `await Student.filter(...)` | `Student.objects.filter(...)` | `select(Student).where(...)` | `SELECT ... WHERE` |
| 取一条 | `get` / `get_or_none` / `first` | `get` / `first` | `scalars().first()` | `LIMIT 1` |
| 插入 | `await Student.create(...)` | `Student.objects.create(...)` | `session.add(obj)` | `INSERT` |
| 批量插入 | `bulk_create` | `bulk_create` | `session.execute(insert())` | 多值 INSERT |
| 更新 | `filter().update()` | `.update()` | `update()` | `UPDATE` |
| 删除 | `filter().delete()` | `.delete()` | `delete()` | `DELETE` |
| 事务 | `async with in_transaction()` | `transaction.atomic()` | `session.begin()` | `BEGIN/COMMIT` |
| 预取 | `select_related` / `prefetch_related` | `select_related` / `prefetch_related` | `joinedload` / `selectinload` | `JOIN` |
| 迁移 | Aerich | `makemigrations/migrate` | Alembic | 手写 ALTER |
| 异步 | 原生 async | 4.1+ 部分支持 | async 扩展 | 取决驱动 |

---

## 结语：一条 JR 曲线

1. **能跑**（第 1–7 章）：建库、配置、模型、建表、CRUD。
2. **能对**（第 8–11 章）：查询正确、关系清楚、事务可靠、并发安全。
3. **能维护**（第 12–15 章）：分层、契约、测试、排错、性能、迁移。
4. **能上线**（第 17 章）：纪律比技巧重要。

回到最初的问题——**"有没有教 ORM 的完整流程"**：这份文档就是。它和《后端逐行精讲》的分工是：

- 《后端逐行精讲》：读**这一份代码**，每一行为什么这么写、SQL 长什么样；
- 本篇：从**空目录**走一遍，每一步做什么、为什么、怎么验收。

两份对照着看效果最好：先读本篇第 5、8 章建立骨架，再回《逐行精讲》看真实项目的 130 行是怎么落地的。






---

