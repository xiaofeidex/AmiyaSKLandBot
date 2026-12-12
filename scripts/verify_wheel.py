"""校验 wheel 是否完整包含源码、模板资源与迁移文件。

用法：
    python scripts/verify_wheel.py dist/nonebot_plugin_skland-0.10.11-py3-none-any.whl
"""

from __future__ import annotations

import hashlib
import sys
import zipfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "nonebot_plugin_skland"
REQUIRED_SUFFIXES = (".py", ".jinja2", ".css", ".js", ".otf", ".png", ".jpg", ".jpeg", ".svg")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    if len(sys.argv) != 2:
        print("用法：python scripts/verify_wheel.py <wheel>", file=sys.stderr)
        return 2
    wheel = Path(sys.argv[1])
    errors: list[str] = []

    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())

        if any(name.startswith("nonebot_plugin_skland/migrations/") for name in names) is False:
            errors.append("wheel 缺少 migrations/")

        resource_entries = [name for name in names if name.startswith("nonebot_plugin_skland/resources/")]
        if not resource_entries:
            errors.append("wheel 缺少 resources/")

        source_files = [
            path for path in PKG.rglob("*") if path.is_file() and path.suffix.lower() in REQUIRED_SUFFIXES
        ]
        missing = []
        mismatched = []
        for path in source_files:
            entry = path.relative_to(ROOT).as_posix()
            if entry not in names:
                missing.append(entry)
                continue
            if sha256(archive.read(entry)) != sha256(path.read_bytes()):
                mismatched.append(entry)

        if missing:
            errors.append(f"缺少 {len(missing)} 个源码文件，例如：{missing[:5]}")
        if mismatched:
            errors.append(f"{len(mismatched)} 个文件内容不一致，例如：{mismatched[:5]}")

        print(f"wheel: {wheel.name}")
        print(f"  条目总数: {len(names)}")
        print(f"  源文件: {len(source_files)}（缺失 {len(missing)}）")
        print(f"  资源文件: {len(resource_entries)}")

    if errors:
        print("\n校验失败：", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    print("校验通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
