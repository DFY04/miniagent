"""生成数据加载器：JSONL，每行 {question, answer, reference?}。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List


def load_generated(path: str | Path) -> List[Dict[str, Any]]:
    p = Path(path)
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
