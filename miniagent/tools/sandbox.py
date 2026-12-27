"""轻量 Python 计算与画图工具，适合降低受信任脚本误操作的影响。

先检查源码与输入，再在独立临时目录中启动隔离模式解释器。父进程限制
运行时间和管道读取量，只导出符合大小与数量限制的图片，退出后清理现场。

边界：子进程仍使用当前系统账户，解释器可用虚拟环境中的第三方包。
这里没有操作系统级的文件、网络、进程树、内存或磁盘隔离。图片限额
只约束导出量。不要用此工具运行敌意代码或开放给不受信任的用户。

【用法】

    from miniagent.tools.sandbox import PythonSandbox

    out = PythonSandbox().call({'code': 'print(1 + 1)'})
    # out 是一个 JSON 字符串：
    #   {"status": "ok", "reason": "", "stdout": "2\\n", "stderr": "",
    #    "images": [], "elapsed": 0.05}

    sb = PythonSandbox(cfg={'timeout': 5, 'max_timeout': 20})

【返回的 status 有四种】

    ok       成功（returncode == 0）
    rejected 源码或输入检查未通过（代码没执行）
    timeout  超时被杀
    error    执行失败、输出超限或产物超限
"""
from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path, PureWindowsPath
from typing import Any, Dict, List, Optional, Tuple, Union

from miniagent.core.tool import BaseTool, tool


# ============================================================================
# ① 禁名单
# ============================================================================

# 危险【模块】的「顶层名」。
# 用顶层名（alias.name.split('.')[0]）比对，这样 `import os.path` 和
# `import urllib.request` 也能被拦住 —— 只比对全名的话会漏掉一大片。
FORBIDDEN_MODULES = frozenset({
    # --- 文件系统：能读写删任意路径 ---
    'os', 'shutil', 'pathlib', 'glob', 'tempfile', 'fileinput',
    'sqlite3', 'dbm', 'shelve',
    # --- 进程 / 线程 / 系统底层 ---
    'subprocess', 'multiprocessing', 'threading', 'signal',
    'ctypes', 'pty', 'resource', 'platform', 'sys',
    # --- 网络：能外联、能当内网跳板 ---
    'socket', 'ssl', 'http', 'urllib', 'requests', 'ftplib',
    'smtplib', 'telnetlib', 'webbrowser', 'xmlrpc', 'asyncio',
    # --- 动态加载 / 反序列化：绕过静态检查的常用手段 + 直接代码执行 ---
    'importlib', 'builtins', '__builtin__', 'pickle', 'marshal',
    # --- 隐私 ---
    'getpass', 'pwd', 'grp',
})

# 危险【内建函数】。
# `__import__` 是绕过 `import` 关键字检查的头号手段，必须封。
# getattr/setattr 是"用字符串拿属性"的通用绕过通道，一并封（代价是容易误杀，
# 这里选择"宁严勿松"——沙箱是最后一道机械防线）。
FORBIDDEN_CALLS = frozenset({
    '__import__', 'eval', 'exec', 'compile',
    'globals', 'locals', 'vars',
    'getattr', 'setattr', 'delattr',
    'input', 'breakpoint', 'exit', 'quit',
})

# open() 里出现这些字符之一，就算"要写"。
_WRITE_CHARS = 'wax+'

# 由宿主固定限额，不接受工具参数覆盖。
_MAX_SOURCE_BYTES = 64 * 1024
_MAX_INPUT_FILES = 16
_MAX_INPUT_BYTES = 4 * 1024 * 1024
_MAX_STREAM_BYTES = 1024 * 1024  # stdout、stderr 各自的限额
_MAX_CAPTURE_CHARS = 4000
_MAX_IMAGES = 8
_MAX_IMAGE_BYTES = 4 * 1024 * 1024
_MAX_TOTAL_IMAGE_BYTES = 16 * 1024 * 1024
_IMAGE_SUFFIXES = frozenset({'.png', '.jpg', '.jpeg', '.svg', '.gif', '.pdf'})

# 哨兵：区分"没写 mode 参数"和"写了但值读不出来"。
_MISSING = object()


# ============================================================================
# ② 静态检查（用 AST，不用正则）
# ============================================================================
#
# 为什么不用正则？
#   `re.search(r'import\s+os', src)` 有两个方向的错：
#     · 误杀：`print("import os")` 里只是字符串，也被拦；
#     · 漏杀：`__import__("os")`、`import  os`（多个空格能过正则，但更花哨的写法过不了）。
#   ast.parse 先把源码变成【语法树】，注释和字符串天然不在 Import 节点里，
#   顺便还白送一个语法检查。
#
# AST 只能判断源码中可见的行为，不能限制第三方库内部的系统调用。


class SandboxRejected(Exception):
    """静态检查没通过。工具会把它转成一段说明回给 LLM，而不是抛出去炸主循环。"""


def _literal_str(node: Optional[ast.AST]) -> Optional[str]:
    """把 AST 节点还原成字符串字面量；不是字面量就返回 None。

    py3.8 之前字面量节点叫 ast.Str，3.8+ 统一成 ast.Constant。
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _open_mode(call: ast.Call) -> Optional[str]:
    """取出 open(...) 的 mode 参数。

    返回：
        'r'   —— 压根没写 mode（Python 默认就是只读）
        'w'   —— 字面量，能看清楚
        None  —— 写了 mode 但它不是字面量（比如是个变量），静态看不出来
                 → 交给调用方按"拒绝"处理（fail closed，宁拒勿放）
    """
    node: Any = _MISSING
    if len(call.args) >= 2:
        node = call.args[1]                      # open(path, mode)
    else:
        for kw in call.keywords:
            if kw.arg == 'mode':                 # open(path, mode="w")
                node = kw.value
                break

    if node is _MISSING:
        return 'r'
    return _literal_str(node)


def _check_path(call: ast.Call, name: str, inputs: set[str]) -> Optional[str]:
    """检查 open(file=...) 和 savefig(fname=...)，记录需暂存的输入文件。"""
    if any(kw.arg is None for kw in call.keywords):
        return f'{name}() 不支持展开关键字参数'
    key = 'file' if name == 'open' else 'fname'
    node = call.args[0] if call.args else next((k.value for k in call.keywords if k.arg == key), None)
    raw = _literal_str(node)
    if not raw or '\x00' in raw:
        return f'{name}() 的路径必须是非空字符串字面量'
    # 同时识别 Windows 盘符、UNC 和 POSIX 根路径。
    p = PureWindowsPath(raw)
    if p.drive or p.root:
        return f'禁止用绝对路径 {name}(...)'
    if '..' in p.parts:
        return '禁止用 .. 跳出沙箱工作目录'
    if ':' in raw or not p.parts:
        return '无效的相对路径'
    if name == 'savefig':
        if len(p.parts) != 1 or (p.suffix and p.suffix.lower() not in _IMAGE_SUFFIXES):
            return 'savefig() 请使用工作目录下的图片文件名，例如 plot.png'
    else:
        inputs.add(raw)
        if len(inputs) > _MAX_INPUT_FILES:
            return f'最多读取 {_MAX_INPUT_FILES} 个输入文件'
    return None


def _check_open_call(call: ast.Call, inputs: set[str]) -> Optional[str]:
    """open(...) 系列的全部静态检查：路径不许越界 + 不许写。"""
    path_reason = _check_path(call, 'open', inputs)
    if path_reason is not None:
        return path_reason
    mode = _open_mode(call)
    if mode is None:
        return 'open() 的 mode 不是字面量，无法确认是只读'
    if any(ch in mode for ch in _WRITE_CHARS):
        return (f'禁止以写入方式 open(...)'
                f'（mode={mode!r}）。画图请用 plt.savefig("xx.png")')
    return None


def check_source(source: str, *, _inputs: Optional[set[str]] = None) -> Optional[str]:
    """静态检查源码。

    Returns:
        None            —— 通过，可以执行
        str（拒绝原因）  —— 不通过，直接拒绝（原因会回给 LLM，让它自己改）
    """
    inputs = _inputs if _inputs is not None else set()
    if not isinstance(source, str) or not source.strip():
        return 'code 必须是非空字符串'
    try:
        if len(source) > _MAX_SOURCE_BYTES or len(source.encode('utf-8')) > _MAX_SOURCE_BYTES:
            return f'源码超过 {_MAX_SOURCE_BYTES} 字节'
        tree = ast.parse(source)
    except SyntaxError as exc:
        # 白送的好处：语法错误在这里就被挡下了，不用等子进程报错。
        return f'语法错误（第 {exc.lineno} 行）: {exc.msg}'
    except (RecursionError, ValueError):
        return '源码过于复杂或无法解析'

    for node in ast.walk(tree):
        # ---------- import xxx ----------
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split('.')[0]
                if root in FORBIDDEN_MODULES:
                    return f'第 {node.lineno} 行：禁止 import 模块 `{alias.name}`'

        # ---------- from xxx import yyy ----------
        # ★ 很多人只检查 ast.Import，漏了 ast.ImportFrom —— `from os import path`
        #   和 `import os` 一样危险，一定要一起拦。
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or '').split('.')[0]
            if root in FORBIDDEN_MODULES:
                return f'第 {node.lineno} 行：禁止 from {node.module} import ...'

        # ---------- 函数调用 ----------
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in FORBIDDEN_CALLS:
                return f'第 {node.lineno} 行：禁止调用 {func.id}()'
            name = func.id if isinstance(func, ast.Name) else getattr(func, 'attr', '')
            if name in ('open', 'savefig'):
                reason = (_check_open_call(node, inputs) if name == 'open'
                          else _check_path(node, name, inputs))
                if reason:
                    return f'第 {node.lineno} 行：{reason}'

    return None


# ============================================================================
# ③ 执行器
# ============================================================================

def _clip(text: str, limit: int = _MAX_CAPTURE_CHARS) -> str:
    if len(text) <= limit:
        return text
    marker = '\n... [省略部分输出] ...\n'
    half = (limit - len(marker)) // 2
    return text[:half] + marker + text[-half:]


def _child_env(home: Path) -> Dict[str, str]:
    """不继承父进程的密钥、代理和 Python 搜索路径。缓存只存活一轮。"""
    env = {key: os.environ[key] for key in ('SYSTEMROOT', 'WINDIR') if key in os.environ}
    for key in ('HOME', 'USERPROFILE', 'TEMP', 'TMP', 'TMPDIR', 'MPLCONFIGDIR', 'XDG_CACHE_HOME'):
        env[key] = str(home)
    env.update(MPLBACKEND='Agg', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
    return env


def _stage_inputs(root: Optional[Path], work: Path, names: set[str]) -> set[Path]:
    """仅复制源码显式读取的普通文件。总量按实际复制的字节计。"""
    staged: set[Path] = set()
    if root is None:
        return staged
    remaining = _MAX_INPUT_BYTES
    for name in sorted(names):
        src = root / name
        if src.resolve() != src:
            raise SandboxRejected('输入路径不能含链接或越过工作目录')
        if not src.exists():
            continue  # 交给用户代码处理 FileNotFoundError
        if not src.is_file() or src.stat().st_size > remaining:
            raise SandboxRejected(f'仅接受普通文件，输入总计不得超过 {_MAX_INPUT_BYTES} 字节')
        with src.open('rb') as stream:
            data = stream.read(remaining + 1)
        if len(data) > remaining:
            raise SandboxRejected('输入总字节数超限')
        remaining -= len(data)
        dst = work / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        staged.add(dst)
    return staged


def _collect_images(work: Path, root: Optional[Path], staged: set[Path]) -> List[str]:
    """只发布本次生成的普通文件。任一产物超限则整批拒绝。"""
    paths: List[Path] = []
    total = 0
    with os.scandir(work) as entries:
        for index, entry in enumerate(entries):
            if index >= 64:
                raise ValueError('工作目录条目过多')
            p = Path(entry.path)
            if p in staged or p.suffix.lower() not in _IMAGE_SUFFIXES:
                continue
            if not entry.is_file(follow_symlinks=False) or p.resolve() != p:
                raise ValueError('图片必须是本轮工作目录中的普通文件')
            # Windows 的 DirEntry.stat() 不提供准确的硬链接数。
            stat = p.stat(follow_symlinks=False)
            total += stat.st_size
            if stat.st_nlink != 1 or not 0 < stat.st_size <= _MAX_IMAGE_BYTES:
                raise ValueError(f'图片须为独立的非空文件，单张最多 {_MAX_IMAGE_BYTES} 字节')
            if len(paths) >= _MAX_IMAGES or total > _MAX_TOTAL_IMAGE_BYTES:
                raise ValueError(f'图片最多 {_MAX_IMAGES} 张，合计最多 {_MAX_TOTAL_IMAGE_BYTES} 字节')
            paths.append(p)
    if not paths:
        return []
    # 独立分配产物目录，避免覆盖调用方文件。缓存和脚本仍随临时目录删除。
    target = Path(tempfile.mkdtemp(prefix='miniagent_images_', dir=root)).resolve()
    try:
        for p in sorted(paths):
            shutil.move(str(p), str(target / p.name))
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return sorted(str(target / p.name) for p in paths)


def _execute(script: Path, work: Path, timeout: float) -> Tuple[str, str, str, str]:
    """两条管道并发读取。任意一路超出预算即终止直接子进程。"""
    buffers = [bytearray(), bytearray()]
    overflow = threading.Event()
    failed = threading.Event()
    with subprocess.Popen(
        [sys.executable, '-I', '-B', '-u', '-X', 'utf8', str(script)],
        env=_child_env(script.parent), cwd=work, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
    ) as proc:
        def drain(pipe: Any, dest: bytearray) -> None:
            try:
                while True:
                    # 多读一个字节区分「恰好达到上限」和「仍在输出」。
                    left = _MAX_STREAM_BYTES - len(dest)
                    chunk = pipe.read(min(65536, left + 1))
                    if not chunk:
                        return
                    dest.extend(chunk[:left])
                    if len(chunk) > left:
                        overflow.set()
                        break
            except (OSError, ValueError):
                failed.set()
            proc.kill()

        readers = [threading.Thread(target=drain, args=(pipe, dest), daemon=True)
                   for pipe, dest in zip((proc.stdout, proc.stderr), buffers)]
        timed_out = False
        try:
            for reader in readers:
                reader.start()
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            for reader in readers:
                if reader.ident is not None:
                    reader.join(timeout=1)
        stdout, stderr = [_clip(b.decode('utf-8', 'replace').replace('\r\n', '\n')) for b in buffers]
        if timed_out:
            return 'timeout', f'执行超过 {timeout} 秒，已终止子进程', stdout, stderr
        if overflow.is_set():
            return 'error', f'标准输出或错误输出超过 {_MAX_STREAM_BYTES} 字节', stdout, stderr
        if failed.is_set() or any(r.is_alive() for r in readers):
            return 'error', '子进程输出未完整读取', stdout, stderr
        if proc.returncode:
            return 'error', f'子进程退出码 {proc.returncode}', stdout, stderr
        return 'ok', '', stdout, stderr


def run_code(source: str,
             *,
             timeout: int = 10,
             keep_dir: Optional[str] = None) -> Dict[str, Any]:
    """每轮使用独立临时目录。keep_dir 作为显式输入根目录和产物存放位置。

    请只提供本任务可读的专用目录。通过 open() 声明的相对路径才会被暂存。
    成功返回的图片由调用方保管与删除，失败或超时不导出任何文件。
    """
    inputs: set[str] = set()
    reason = check_source(source, _inputs=inputs)
    result: Dict[str, Any] = {
        'status': 'rejected', 'reason': _clip(reason or ''), 'stdout': '', 'stderr': '',
        'images': [], 'elapsed': 0.0,
    }
    if reason:
        return result
    started = time.monotonic()
    try:
        root = Path(keep_dir).resolve() if keep_dir else None
        if root:
            root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='miniagent_run_') as directory:
            home = Path(directory).resolve()
            work = home / 'work'
            work.mkdir()
            staged = _stage_inputs(root, work, inputs)
            script = home / 'main.py'
            script.write_text(source, encoding='utf-8')
            status, message, stdout, stderr = _execute(script, work, timeout)
            result.update(status=status, reason=message, stdout=stdout, stderr=stderr)
            if status == 'ok':
                result['images'] = _collect_images(work, root, staged)
    except SandboxRejected as exc:
        result.update(status='rejected', reason=str(exc))
    except (OSError, ValueError, RuntimeError) as exc:
        result.update(status='error', reason=_clip(f'沙箱执行失败：{exc}'), images=[])
    result['elapsed'] = round(time.monotonic() - started, 3)
    return result


# ============================================================================
# ④ 工具（给 Agent 用）
# ============================================================================

@tool('python_sandbox')
class PythonSandbox(BaseTool):
    """在受限子进程里执行 Python 代码（轻量、无 Docker）。"""

    name = 'python_sandbox'
    description = (
        '在本机子进程中计算和画图。仅用于受信任的代码。'
        '禁止 import os/subprocess/socket 等模块。open() 限只读相对路径字面量。'
        '请用 plt.savefig("plot.png") 保存到当前目录，最多 8 张，每张 4 MiB，合计 16 MiB。'
        '超时或任一标准输出流超过 1 MiB 会终止进程。返回 JSON 字符串。'
    )
    parameters: Dict[str, Any] = {
        'type': 'object',
        'properties': {
            'code': {
                'type': 'string',
                'description': '要执行的 Python 源码',
            },
            'timeout': {
                'type': 'integer',
                'description': '超时秒数（默认 10，实际会被夹到 cfg.max_timeout 以内）',
            },
        },
        'required': ['code'],
    }

    def __init__(self, cfg: Optional[dict] = None):
        super().__init__(cfg)
        # 默认超时；可用 cfg={'timeout': 5} 覆盖
        self.default_timeout = int(self.cfg.get('timeout', 10))
        # ★ 上限。LLM 是可以通过参数传 timeout 的 ——
        #   如果不封顶，它传个 timeout=99999 就把"超时保护"自己拆了。
        #   凡是【LLM 能控制的参数】，都要在服务端夹到安全区间。
        self.max_timeout = max(1, int(self.cfg.get('max_timeout', 30)))
        self.default_timeout = max(1, min(self.default_timeout, self.max_timeout))
        # 专用输入目录，成功时也用于保留产物子目录。
        self.workdir: Optional[str] = self.cfg.get('workdir')

    # ------------------------------------------------------------------
    def call(self, params: Union[str, dict], **kwargs) -> str:
        """执行代码。params 是 {'code': ..., 'timeout': ...}（dict 或 JSON 字符串）。

        约定：永远返回字符串，永远不抛异常。
        失败信息也当成正常结果回给 LLM —— 让它自己看报错改代码，这是 Agent 的自我修复能力。
        """
        # 解析参数也可能失败（LLM 偶尔会吐出半个 JSON），
        # 所以这里也要兜住 —— 工具抛异常 = Agent 主循环被炸。
        try:
            data = self.parse_params(params)
        except (ValueError, TypeError, RecursionError) as exc:
            return json.dumps(
                {'status': 'rejected', 'reason': f'参数不是合法 JSON: {exc}', 'images': []},
                ensure_ascii=False,
            )

        if not isinstance(data, dict):
            return json.dumps(
                {'status': 'rejected', 'reason': '参数必须是一个对象', 'images': []},
                ensure_ascii=False,
            )

        code = data.get('code')
        if not isinstance(code, str) or not code.strip():
            return json.dumps(
                {'status': 'rejected', 'reason': 'code 必须是非空字符串', 'images': []},
                ensure_ascii=False,
            )

        timeout = self._resolve_timeout(data.get('timeout'))
        result = run_code(code, timeout=timeout, keep_dir=self.workdir)
        return json.dumps(result, ensure_ascii=False, indent=2)

    # ------------------------------------------------------------------
    def _resolve_timeout(self, requested: Any) -> int:
        """把 LLM 给的 timeout「夹」到 [1, max_timeout] 区间里。

        三种输入都要能接住：
            None / 没传 / 'abc'  → 用默认值
            -5                   → 抬到 1
            99999                → 压到 max_timeout
        """
        try:
            value = int(requested)
        except (TypeError, ValueError, OverflowError):
            return self.default_timeout
        return max(1, min(value, self.max_timeout))


# ============================================================================
# 自测：不用 pytest，直接跑这个文件也行
# ============================================================================

if __name__ == '__main__':
    sb = PythonSandbox()

    PLOT_CODE = (
        'import matplotlib\n'
        'matplotlib.use("Agg")\n'
        'import matplotlib.pyplot as plt\n'
        'plt.plot([1, 2, 3], [1, 4, 9])\n'
        'plt.title("y = x^2")\n'
        'plt.savefig("plot.png", dpi=80)\n'
        'print("saved")\n'
    )

    def show(title: str, code: str, **extra) -> None:
        print(f'\n=== {title} ===')
        print(sb.call({'code': code, **extra}))

    show('1. 正常计算', 'print("1+1 =", 1 + 1)')
    show('2. 画图 -> 产出 PNG', PLOT_CODE)
    show('3. import os -> 拒绝', 'import os\nprint(os.listdir("."))')
    show('4. __import__ 绕过 -> 也拒绝', 'm = __import__("os")\nprint(m.getcwd())')
    show('5. open(..., "w") -> 拒绝', 'open("evil.txt", "w").write("x")')
    show('6. 字符串里的 import 不误杀', 'print("import os")')
    show('7. 死循环 -> 超时 kill', 'while True:\n    pass\n', timeout=1)
    show('8. 代码有 bug -> status=error', 'raise ValueError("boom")')
