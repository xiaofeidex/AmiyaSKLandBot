"""构建 wheel 并做基本校验。

用法：
    python scripts/build_wheel.py            # 构建到 dist/ 并校验
    python scripts/build_wheel.py --no-check # 只构建
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] not in {"--no-check"}:
        print(f"未知参数：{sys.argv[1]}", file=sys.stderr)
        return 2

    subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "--outdir", str(DIST)],
        cwd=ROOT,
        check=True,
    )
    wheels = sorted(DIST.glob("nonebot_plugin_skland-*.whl"))
    if not wheels:
        print("构建完成但未找到 wheel", file=sys.stderr)
        return 1
    print(f"构建完成：{wheels[-1]}")

    if "--no-check" not in sys.argv:
        subprocess.run([sys.executable, str(ROOT / "scripts" / "verify_wheel.py"), str(wheels[-1])], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
