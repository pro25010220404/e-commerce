"""导出 OpenAPI 契约到 ``docs/openapi.json``。

用法（在 backend 目录执行）::

    python scripts/export_openapi.py

直接调用 ``app.openapi()`` 生成 schema，不启动 HTTP 服务、不连接数据库，
可在 CI、本地开发或容器内重复执行。前端可据此生成类型或做契约对比。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.main import app  # noqa: E402

DEFAULT_OUTPUT = ROOT / "docs" / "openapi.json"


def main() -> None:
    """生成并写入 OpenAPI JSON。"""
    output = DEFAULT_OUTPUT
    output.parent.mkdir(parents=True, exist_ok=True)

    schema = app.openapi()
    output.write_text(
        json.dumps(schema, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    paths = len(schema.get("paths") or {})
    print(f"OpenAPI schema written: {output}")
    print(f"openapi={schema.get('openapi')} paths={paths} title={schema.get('info', {}).get('title')}")


if __name__ == "__main__":
    main()
