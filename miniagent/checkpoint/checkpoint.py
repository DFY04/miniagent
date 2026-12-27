"""Checkpoint：用同一个 step 编号，把「上下文」和「外部文件」两个世界同步回滚。

【要解决的问题】
    Agent 跑任务时，会同时改变两个世界：
      1. 上下文世界 —— messages 列表不断 append assistant / function 消息
      2. 文件世界   —— 工具把磁盘上的文件改掉（写、删、建）

    上一版 AgentCheckpoint 只能回滚「文件世界」：磁盘文件是恢复了，但上下文
    还停在"这件事已经做过"的状态，模型会以为办完了，接着往下推理 ——
    两个世界就此错位。

【核心思想：step 是连接两个世界的钥匙】
    我们给两个世界里的每一样东西都盖上同一个 step 编号：

        上下文世界：Message.step            （上一讲加的）
        文件世界  ：file_ops.step / tool_calls.step （sqlite 表）

    于是「回滚到 step N 之前」就被翻译成两句对称的话：

        上下文：删掉所有 step >= N 的消息
        文件  ：把 step >= N 的文件操作恢复掉

    一句话：两个世界共用一个时钟，回滚时把两个世界都拨回同一个时刻。

【为什么 step 从 0 开始】
    要和 Agent 主循环 `for step in range(max_steps)`、以及 Message.step 对齐。
    常见写法是 1 起（`COALESCE(MAX(step), 0) + 1`）；这里统一改成 0 起
    （`COALESCE(MAX(step), -1) + 1`），否则两个世界会差 1。

【方案 A：step 只有一个真相来源（本文件采用）】
    Checkpoint 不再自己"数"步数（原来 log_tool_call 里有 self.step += 1），
    而是由 agent 每轮循环开头调用 begin_step(step)，把【循环变量】照进来：

        for step in range(...):
            ckpt.begin_step(step)     ← 唯一时钟来源
            reply.step = step         ← 上下文用同一个 step
            Message.function(..., step=step)

    这样上下文和文件用的是同一个变量，不再靠"每轮恰好调一次 log_tool_call"的约定。
    好处：万一某轮漏调了 log_tool_call，下一轮 begin_step 会把步号纠回来（自愈）。
"""
from __future__ import annotations

import shutil
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List


# tool_calls 的列定义（新库建表和旧库迁移共用同一份，避免两处定义飘掉）。
# ★ 主键是 (step, seq) 而不是 step 单列：一步里可能调多个工具
#   （OpenAI 的并行 tool_calls），seq 表示"这一步里的第几次调用"。
_TOOL_CALLS_COLUMNS = """
    step   INTEGER NOT NULL,
    seq    INTEGER NOT NULL,   -- 同一步里的第几次工具调用（0 起）
    tool   TEXT NOT NULL,
    input  TEXT,
    output TEXT,
    ts     TEXT NOT NULL,
    PRIMARY KEY (step, seq)
"""


class Checkpoint:
    """操作前存档 / 出错后「上下文 + 文件」一起回滚。

    用法（方案 A：step 由 agent 的循环变量显式驱动）：
        ckpt = Checkpoint(root, messages)   # messages 必须是 agent 正在用的那个 list 对象

        start = ckpt.step                   # 新跑=0；回滚/重启后=恢复点
        for step in range(start, start + max_steps):
            ckpt.begin_step(step)                   # ★ 唯一时钟：把循环变量照进来
            reply = llm.chat(messages)
            reply.step = step                       # 上下文世界：盖上【同一个】步号
            messages.append(reply)
            ...
            ckpt.snapshot_file(path)                # 文件世界：改之前存档
            observation = tool(...)
            ckpt.log_tool_call(name, args, observation)   # 只记账，不推进时钟
            messages.append(Message.function(..., step=step))   # 又一个【同一个】步号

        ckpt.rollback(1)    # 两个世界一起回到 step 1 之前
    """

    def __init__(self, root: str, messages: List[Any]):
        self.root = Path(root).resolve()
        self.messages = messages                # ★ 保存 list 的引用（回滚时原地截断它）
        self.meta_dir = self.root / ".agent"
        self.shadow_dir = self.meta_dir / "checkpoints"
        self.log_db = self.meta_dir / "checkpoints.db"

        self._check_direct_path(self.shadow_dir)
        self.shadow_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()
        self.step = self._get_latest_step()     # 0 起：空库时是 0

    # ============================================================
    #  基础设施
    # ============================================================

    @staticmethod
    def _check_direct_path(path: Path) -> None:
        """拒绝已被符号链接或 Windows 目录联接重定向的存档、恢复路径。"""
        if path.resolve() != path:
            raise ValueError(f"路径已重定向，拒绝操作：{path}")

    @contextmanager
    def _connect(self):
        self._check_direct_path(self.log_db)
        # sqlite3 的 with 只提交/回滚，不关闭文件句柄。Windows 会因此锁住工作目录。
        with closing(sqlite3.connect(self.log_db, timeout=30)) as conn, conn:
            conn.execute("PRAGMA journal_mode=WAL")
            yield conn

    def _init_db(self):
        with self._connect() as conn:
            conn.executescript(f"""
                CREATE TABLE IF NOT EXISTS tool_calls ({_TOOL_CALLS_COLUMNS});

                CREATE TABLE IF NOT EXISTS file_ops (
                    step     INTEGER NOT NULL,
                    op       TEXT    NOT NULL,   -- 'modified' | 'created'
                    rel_path TEXT    NOT NULL,   -- 相对 root 的路径
                    PRIMARY KEY (step, rel_path)
                );
            """)
            self._migrate_legacy_tool_calls(conn)

    def _migrate_legacy_tool_calls(self, conn) -> None:
        """把旧库的 tool_calls（step 单列主键）无损升级成 (step, seq) 复合主键。

        为什么必须显式迁移：`CREATE TABLE IF NOT EXISTS` 不会改动已存在的表结构，
        旧库文件会一直卡在老 schema 上，升级后第一次"一步两工具"照样 IntegrityError。

        旧库里一步只有一条工具调用，所以补 seq=0 就能完整搬过来。
        sqlite 不支持删主键 → rename + 重建 + 回填 + 删旧表。
        """
        cols = {row[1] for row in conn.execute("PRAGMA table_info(tool_calls)")}
        if 'seq' in cols:
            return
        conn.executescript(f"""
            ALTER TABLE tool_calls RENAME TO tool_calls_legacy;
            CREATE TABLE tool_calls ({_TOOL_CALLS_COLUMNS});
            INSERT INTO tool_calls (step, seq, tool, input, output, ts)
                SELECT step, 0, tool, input, output, ts FROM tool_calls_legacy;
            DROP TABLE tool_calls_legacy;
        """)

    def _get_latest_step(self) -> int:
        """恢复上次进度：下一步 = 已记录的最大 step + 1。

        为什么用 COALESCE(MAX(step), -1) 而不是 0：
            0 起的话，空库要返回 0，而不是 1。
            空库 MAX 是 NULL → COALESCE 成 -1 → +1 = 0。✓
        """
        with self._connect() as conn:
            # 文件可能已存档、甚至已写入，工具日志却尚未提交。两张表都要算入。
            row = conn.execute(
                "SELECT COALESCE(MAX(last_step), -1) FROM ("
                "SELECT MAX(step) AS last_step FROM tool_calls "
                "UNION ALL SELECT MAX(step) FROM file_ops)"
            ).fetchone()
        return row[0] + 1

    def next_step(self) -> int:
        """新一轮的起点。避免本轮撤销操作误伤此前已落盘的写入。"""
        return max(self.step, self._get_latest_step())

    def bind(self, messages: List[Any]) -> None:
        """★ 把回滚目标换成另一份消息列表（原地回滚会改它）。

        【为什么需要这个方法】
            Checkpoint 是在构造时抓住 list 的【引用】的，回滚时 `self.messages[:] = kept`
            原地截断的就是那个 list。但 Agent 每轮 run(messages) 收到的 list 可能不同：
              - 有 mem 时 → 上下文是 mem.message（构造时就绑好了）
              - 没 mem 时 → 上下文是 run() 传进来的那个 list（构造时还不知道是谁）
            所以 run() 一开头就调一次 bind()，保证「回滚的那份」和「模型正在读的那份」
            永远是同一个对象。
        """
        self.messages = messages

    def _rel(self, file_path) -> Path:
        """任意路径 → 相对 root 的路径；越界报错。"""
        p = Path(file_path).resolve()
        try:
            rel = p.relative_to(self.root)
        except ValueError as exc:
            raise ValueError(f"{p} 不在 root ({self.root}) 内") from exc
        if not rel.parts or any(part.rstrip(" .").casefold() == ".agent" for part in rel.parts):
            raise ValueError(f"不能操作工作目录本身或 .agent 保留目录：{p}")
        return rel

    def _snapshot_path(self, step: int, rel: Path) -> Path:
        path = self.shadow_dir / f"step-{step:04d}" / rel
        self._check_direct_path(path)
        return path

    def _abs(self, rel_path) -> Path:
        """相对路径 → 绝对路径（给人看的，日志/打印都用绝对路径）。"""
        return (self.root / Path(rel_path)).resolve()

    # ============================================================
    #  文件世界：改之前存档
    # ============================================================

    def snapshot_file(self, file_path) -> Path:
        """在「动手修改」之前调用。

        - 文件已存在 → 复制到 shadow_dir/step-XXXX/<相对路径>，记为 'modified'
        - 文件不存在 → 不复制，记为 'created'（回滚时删掉即可）

        同一步内重复写同一文件时，只保留第一次操作之前的状态。
        返回相对 root 的 Path。
        """
        rel = self._rel(file_path)
        src = self.root / rel
        step = self.step
        with self._connect() as conn:
            # 先锁定写事务再检查，避免第二次复制覆盖旧快照。Path 按当前系统比较大小写。
            conn.execute("BEGIN IMMEDIATE")
            for saved, op in conn.execute("SELECT rel_path, op FROM file_ops WHERE step=?", (step,)):
                if Path(saved) == rel:
                    if op == "modified" and not self._snapshot_path(step, rel).is_file():
                        raise FileNotFoundError(f"步骤 {step} 的快照缺失：{rel}")
                    return Path(saved)

            if src.exists() and not src.is_file():
                raise ValueError(f"只能对普通文件存档：{src}")
            op = "created"
            if src.is_file():
                dest = self._snapshot_path(step, rel)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
                op = "modified"
            conn.execute(
                "INSERT INTO file_ops (step, op, rel_path) "
                "VALUES (?, ?, ?)",
                (step, op, str(rel)),
            )

        print(f"[snapshot] step-{step:04d}  {op:<8} {src}")
        return rel

    # ============================================================
    #  唯一时钟：step 由 agent 的循环变量驱动（方案 A）
    # ============================================================

    def begin_step(self, step: int) -> None:
        """★ agent 每轮循环开头调用：把「现在第几步」显式照进来。

        这是【唯一】的时钟来源——Checkpoint 不再自己数步数，只是镜像
        agent 的循环变量，所以上下文和文件的编号不可能错开。

        必须在【这一轮任何 snapshot_file 之前】调用：
            snapshot_file 用 self.step 决定存到哪个 step-XXXX 目录，
            照晚了就会把这一轮的文件存进上一轮的目录。

        自愈：就算上一轮漏调了 log_tool_call，这里也会把步号直接设成正确值，
        不会像"自己 += 1"那样越错越远。
        """
        if step < 0:
            raise ValueError("step 不能为负数")
        self.step = step

    # ============================================================
    #  文件世界：记录这一步做了什么（只记账，不推进时钟）
    # ============================================================

    def log_tool_call(self, tool: str, tool_input: str, output: str):
        """记一笔工具调用（只记账，不推进时钟）。

        ★ 一步里可能调【多个】工具（并行 tool_calls），所以主键是 (step, seq)：
          seq = 这一步里第几次调用（0 起），用 SQL 里的 MAX(seq)+1 当场算出来。
          旧的 step 单列主键在这里会 IntegrityError，这个 bug 被回归测试钉住了。
        """
        with self._connect() as conn:
            # 一条 SQL 完成"取号 + 插入"：并发的两个工具调用不会读到同一个 seq
            # （写成先 SELECT 再 INSERT 就有这个竞态）。
            conn.execute(
                "INSERT INTO tool_calls (step, seq, tool, input, output, ts) "
                "SELECT ?, COALESCE(MAX(seq), -1) + 1, ?, ?, ?, ? "
                "FROM tool_calls WHERE step = ?",
                (self.step, tool, tool_input, output,
                 datetime.now().isoformat(timespec="seconds"), self.step),
            )
        # ★ 方案 A：这里【没有】 self.step += 1
        #   时钟由 begin_step 推进，记账只负责"记"，不负责"走"。

    # ============================================================
    #  上下文世界：回滚
    # ============================================================

    def _rollback_context(self, target_step: int):
        """删掉上下文里所有 step >= target_step 的消息（原地改 list）。

        关键点：system / user 消息的 step 是 None（不在循环里产生），
        它们永远保留。这样回滚后模型还保有「你是谁 + 用户问了什么」。
        """
        kept = [m for m in self.messages
                if (m.step is None) or (m.step < target_step)]
        self.messages[:] = kept          # ★ 原地替换，外部拿到的还是同一个 list
        print(f"[rollback] 上下文截断到 {len(kept)} 条消息")
        return self.messages

    # ============================================================
    #  文件世界：回滚
    # ============================================================

    def _rollback_files(self, target_step: int):
        self._check_direct_path(self.shadow_dir)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                "SELECT step, op, rel_path FROM file_ops "
                "WHERE step >= ? ORDER BY step ASC",
                (target_step,),
            ).fetchall()
            self._restore_files(rows)
            conn.execute("DELETE FROM tool_calls WHERE step >= ?", (target_step,))
            conn.execute("DELETE FROM file_ops  WHERE step >= ?", (target_step,))

        for d in self.shadow_dir.glob("step-*"):
            try:
                n = int(d.name.split("-", 1)[1])
            except (IndexError, ValueError):
                continue
            if n >= target_step and d.name == f"step-{n:04d}" and d.resolve() == d:
                shutil.rmtree(d, ignore_errors=True)

    def _restore_files(self, rows) -> None:
        # 先验证所有路径和快照，再改任何文件。实际 I/O 中断时保留账本与快照，允许重试。
        earliest: Dict[Path, tuple] = {}
        for s, op, name in rows:
            rel = Path(name)
            dest = self.root / rel
            if rel.anchor or ".." in rel.parts or self._rel(dest) != rel:
                raise ValueError(f"回滚路径无效或已重定向：{name}")
            if dest.exists() and not dest.is_file():
                raise ValueError(f"无法恢复到非普通文件：{dest}")
            if op not in ("created", "modified"):
                raise ValueError(f"未知的文件操作：{op}")
            if op == "modified" and not self._snapshot_path(s, rel).is_file():
                raise FileNotFoundError(f"步骤 {s} 的快照缺失：{rel}")
            earliest.setdefault(rel, (s, op))

        # 同一文件只保留最早那条（后面几步对同一文件的操作，回滚一次就够）
        for rel, (s, op) in earliest.items():
            dest = self.root / rel
            if op == "created":
                # file_ops 只记录文件，无法证明空目录也是这一步创建的。
                dest.unlink(missing_ok=True)
                print(f"[rollback] step-{s:04d}  remove   {dest}")
            else:
                snap = self._snapshot_path(s, rel)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(snap, dest)
                print(f"[rollback] step-{s:04d}  restore  {dest}  ← {snap}")

    # ============================================================
    #  统一入口：两个世界一起回滚
    # ============================================================

    def rollback(self, target_step: int):
        """★ 同步回滚：文件 + 上下文，一个 step 都不差。

        方案 A 下 self.step 表示「当前/最近所处的步号」（0 起），
        合法目标是 0 <= target_step <= self.step（撤销 target 及其之后的所有步）。
        所以 target_step == self.step 是合法的（撤销最近这一步），
        负数和未来的步号均无效。
        """
        if target_step < 0:
            raise ValueError("target_step 不能为负数")
        if target_step > self.step:
            raise ValueError(
                f"target_step={target_step} > 当前 step={self.step}，只能回滚到已走过的步"
            )

        self._rollback_files(target_step)
        self._rollback_context(target_step)
        self.step = target_step
        print(f"[rollback] 已回滚到 step-{target_step:04d} 之前，当前 step = {self.step}")

    # ============================================================
    #  调试用
    # ============================================================

    def dump_state(self):
        """打印两个世界的当前状态（文件路径都用绝对路径）。"""
        with self._connect() as conn:
            print("  tool_calls:")
            for step, seq, tool, inp, out in conn.execute(
                "SELECT step, seq, tool, input, output FROM tool_calls ORDER BY step, seq"
            ):
                print(f"    step={step:<3} seq={seq:<3} {tool:<12} input={inp!r} output={out!r}")

            print("  file_ops:")
            for step, op, rel in conn.execute(
                "SELECT step, op, rel_path FROM file_ops ORDER BY step"
            ):
                print(f"    step={step:<3} {op:<8} {self._abs(rel)}")

        print("  上下文（messages）:")
        for m in self.messages:
            print(f"    step={m.step!r:<5} role={m.role:<9} {m.content!r}")
        print(f"  self.step = {self.step}")
