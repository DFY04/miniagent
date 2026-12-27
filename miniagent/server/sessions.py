"""多会话历史：内存为主，可选 JSONL 落盘。

【为什么要 SessionStore】
    HTTP 是无状态的，但「多轮对话」有状态。服务端必须自己把每一轮的
    用户问题 + Agent 真正产出的消息存起来，下一个同 session_id 的请求
    才能把它们拼到 messages 最前面 —— 否则模型对上一轮完全失忆。

【为什么落盘是可选的】
    默认只在内存里（进程退出即丢），够 demo / 测试用；只有显式传 path
    才写 JSONL。这样单元测试不会因为没有传路径就产生文件副作用，
    也避免把「版本化的对话内容」误提交进 git。

【为什么用 JSONL 而不是一个 JSON 数组】
    追加一行就能写、崩溃时已写的行还在、tail/grep 直接可用 ——
    和 runtime/tracer.py 选 JSONL 的理由一样。

【线程安全】
    uvicorn / TestClient 下每个 run 一个线程，同一个 session 可能被并发
    写。所有读写都在 RLock 里做，保证「读-改-写」不丢消息；JSONL 的
    追加也放在同一把锁里，避免两行 JSON 交错。
"""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Iterable

from miniagent.core.message import FunctionCall, Message

# 一行 JSONL 的形状：
#   {"session_id": "s1", "ts": 1760000000.1, "message": {"role": "user", ...}}
# message 字段用自己定义的扁平结构，而不是 Message.to_dict()：
#   to_dict() 为兼容老格式只输出 function_call（单调用时），且不含 step 以外的
#   编排信息；这里要的是「能无损读回来」，所以 calls 永远存成完整列表。


def _message_to_record(msg: Message) -> dict[str, Any]:
    """把 Message 转成可无损还原的 dict（calls 无论几个都存列表）。"""
    record = {
        'role': msg.role,
        'content': msg.content,
        'name': msg.name,
        'agent_name': msg.agent_name,
        'function_calls': [fc.to_dict() for fc in msg.calls],
        'step': msg.step,
    }
    # 仅保存运行控制字段，避免把任意模型元数据写进对话历史。
    if msg.extra.get('stop_reason'):
        record['stop_reason'] = msg.extra['stop_reason']
    return record


def _message_from_record(data: dict[str, Any]) -> Message:
    """把 JSONL 里的一条 message 还原成 Message。坏数据尽量宽容，不炸整个库。"""
    calls = [
        FunctionCall(
            name=str(call.get('name') or ''),
            arguments=str(call.get('arguments') or '{}'),
        )
        for call in (data.get('function_calls') or [])
        if isinstance(call, dict)
    ]
    return Message(
        role=str(data.get('role') or 'assistant'),
        content=str(data.get('content') or ''),
        name=data.get('name'),
        agent_name=data.get('agent_name'),
        function_call=calls[0] if calls else None,
        function_calls=calls,
        step=data.get('step'),
        extra={'stop_reason': data['stop_reason']} if data.get('stop_reason') else {},
    )


class SessionStore:
    """session_id -> 消息列表。可选的 JSONL 落盘是「只追加」的简单策略。

    用法::

        store = SessionStore()                     # 纯内存
        store = SessionStore('runtime/sessions.jsonl')  # 额外落盘

        store.append('s1', [Message.user('你好')])
        history = store.history('s1')              # 给下一轮 Agent 用
    """

    def __init__(self, path: str | None = None) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, list[Message]] = {}
        self._path = os.path.abspath(path) if path else None
        if self._path:
            # 目录不存在时先建出来：让「第一次 append」不会因为目录缺失而失败
            os.makedirs(os.path.dirname(self._path) or '.', exist_ok=True)
            if os.path.exists(self._path):
                self._load_from_disk()

    # ---------------- 读 ----------------
    @property
    def path(self) -> str | None:
        """JSONL 落盘路径；纯内存模式返回 None。"""
        return self._path

    def get_messages(self, session_id: str) -> list[Message]:
        """返回该会话的全部消息（拷贝，外部随便改不会影响内部状态）。"""
        with self._lock:
            return list(self._sessions.get(session_id, []))

    def history(self, session_id: str) -> list[Message]:
        """返回「拼给 Agent 的上下文历史」。

        为什么要把 system 消息过滤掉：
            system 由 Agent 自己按 system_message 注入。历史里如果再残留一条
            旧的 system，就会出现两条 system（互相矛盾、还浪费 token）。
            让 Agent 每次只注入一条是最省心的做法。
        """
        with self._lock:
            return [m for m in self._sessions.get(session_id, []) if m.role != 'system']

    def has_session(self, session_id: str) -> bool:
        with self._lock:
            return session_id in self._sessions

    def session_ids(self) -> list[str]:
        with self._lock:
            return list(self._sessions)

    def __len__(self) -> int:
        with self._lock:
            return len(self._sessions)

    # ---------------- 写 ----------------
    def append(self, session_id: str, messages: Iterable[Message]) -> None:
        """追加一批消息；传 path 时同步追加到 JSONL。

        为什么先拷贝成 list：
            messages 可能是生成器，必须在锁内一次性物化，否则锁外再迭代
            就既不受保护、也难保证落盘和内存完全一致。
        """
        items = list(messages)
        if not items:
            return
        with self._lock:
            bucket = self._sessions.setdefault(session_id, [])
            bucket.extend(items)
            if self._path:
                self._append_jsonl_locked(session_id, items)

    # ---------------- 内部：JSONL ----------------
    def _append_jsonl_locked(self, session_id: str, messages: list[Message]) -> None:
        """调用方必须已持有 self._lock。每行一个消息，追加 + flush。

        为什么不用常驻文件句柄：
            服务化场景会话数量不定，常驻句柄需要有人负责 close()；
            「每次 open/append/close」在对话量级下开销可忽略，却不会有泄漏。
        """
        with open(self._path, 'a', encoding='utf-8') as fp:  # type: ignore[arg-type]
            for msg in messages:
                record = {
                    'session_id': session_id,
                    'ts': time.time(),
                    'message': _message_to_record(msg),
                }
                fp.write(json.dumps(record, ensure_ascii=False) + '\n')
            fp.flush()

    def _load_from_disk(self) -> None:
        """启动时把已有 JSONL 读回内存，让服务重启后多轮对话还能接上。

        容错策略：最后一行可能因为进程崩溃只写了一半 —— 解析失败就跳过，
        不能因为一行坏数据让整个服务起不来。
        """
        with self._lock:
            with open(self._path, 'r', encoding='utf-8') as fp:  # type: ignore[arg-type]
                for line in fp:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line)
                        session_id = str(record['session_id'])
                        message = _message_from_record(record['message'])
                    except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
                        continue
                    self._sessions.setdefault(session_id, []).append(message)
