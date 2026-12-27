# MiniAgent 服务化镜像（L2）：FastAPI + SSE。
#
# 为什么用 python:3.12-slim 而不是 alpine：
#   - 和本地 / CI 的 Python 版本对齐（TECH_STACK §4.2：Python 3.10+，本机 3.12）；
#   - alpine 是 musl，装某些带编译扩展的包（datasets 的依赖）容易踩坑，
#     slim 是 glibc，wheel 覆盖率最高。
#
# 为什么容器内必须监听 0.0.0.0：
#   127.0.0.1 只回环，宿主机映射端口进不来（新人最常踩的坑）。
FROM python:3.12-slim

# PYTHONDONTWRITEBYTECODE：不生成 __pycache__，镜像更干净；
# PYTHONUNBUFFERED：日志/输出立即刷出，docker logs 才能实时看到；
# PIP_NO_CACHE_DIR：不把 pip 缓存留在镜像层里。
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# ① 先装「Web 层 + 测试」的第三方依赖。
#    这一层只依赖下面这行命令、不依赖业务代码，所以改代码不会让它失效。
RUN pip install --no-cache-dir "fastapi>=0.110" "uvicorn>=0.30" "pytest>=8.0"

# ② 再拷项目清单，把项目本体装成可编辑包（-e：源码改动直接生效）。
#    pyproject.toml 是源码发行版的一部分，必须先于 pip install -e . 到位。
COPY pyproject.toml README.md ./
COPY miniagent ./miniagent
RUN pip install --no-cache-dir -e .

# 容器内对外监听 0.0.0.0；端口 8000 与 __main__.py 默认一致
ENV MINIAGENT_HOST=0.0.0.0 \
    MINIAGENT_PORT=8000

EXPOSE 8000

# 生产入口用 uvicorn 直接跑 app 对象（模块级 app = create_app()）：
#   - exec 形式（JSON 数组）让 uvicorn 成为 PID 1，docker stop 的 SIGTERM
#     能直接送达 -> 优雅关闭（shell 形式会多一层 sh，信号容易丢）；
#   - 本地开发仍可用 `python -m miniagent.server`，两条路跑的是同一个 app。
# 若想改监听地址/端口，覆盖下面两个 ENV 即可（Dockerfile 里写死 0.0.0.0/8000）。
CMD ["uvicorn", "miniagent.server.app:app", "--host", "0.0.0.0", "--port", "8000"]
