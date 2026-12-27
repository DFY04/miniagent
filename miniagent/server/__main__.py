"""``python -m miniagent.server``：用 uvicorn 把 app 跑起来。

为什么监听地址/端口走环境变量：
    容器里必须监听 0.0.0.0（Dockerfile 里设 MINIAGENT_HOST=0.0.0.0），
    本地开发默认 127.0.0.1 更安全（不要无意中把本机服务暴露到局域网）。
    用环境变量而不是命令行参数，是为了让 Dockerfile 的 CMD 保持一行、
    也让部署平台（Render/Fly/K8s）能用它们惯用的注入方式。

用法::

    .venv\\Scripts\\python.exe -m miniagent.server
    MINIAGENT_PORT=9000 .venv\\Scripts\\python.exe -m miniagent.server
"""
from __future__ import annotations

import os


def main() -> None:
    """读环境变量 -> 建 app -> 交给 uvicorn。"""
    # 延迟 import uvicorn：`python -m miniagent.server` 的 --help 类场景
    # 或单测 import 本模块时，不该被迫拉起 uvicorn。
    import uvicorn

    from miniagent.server.app import create_app

    host = os.getenv('MINIAGENT_HOST', '127.0.0.1')
    port = int(os.getenv('MINIAGENT_PORT', '8000'))
    log_level = os.getenv('MINIAGENT_LOG_LEVEL', 'info')

    uvicorn.run(
        create_app(),
        host=host,
        port=port,
        log_level=log_level,
    )


if __name__ == '__main__':
    main()
