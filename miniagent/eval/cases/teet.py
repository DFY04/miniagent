"""显式下载 GAIA 数据。导入此模块不会发起网络请求。"""
import os
import sys


def main() -> int:
    token = os.getenv("HF_TOKEN", "").strip()
    if not token:
        print("请先配置 HF_TOKEN 并确认有权下载 GAIA。", file=sys.stderr)
        return 2
    from huggingface_hub import snapshot_download

    snapshot_download(repo_id="gaia-benchmark/GAIA", repo_type="dataset",
                      local_dir="./data/gaia", token=token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
