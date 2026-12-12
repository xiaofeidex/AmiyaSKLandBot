"""集成战略（肉鸽）汇总：为「DOCTOR PROFILE」卡片提供 6 个主题的一行数据。

6 个主题 = 6 次签名请求，所以：
- 并发发（约 1s）
- 结果按角色缓存（默认 10 分钟）
- 任何一个主题失败都只是少一行，不影响整张卡片

注意：这里只接收**普通字符串**，不接收 ORM 对象。
调用方在 `session.commit()` 之后才来取数据，而 commit 会让 ORM 属性过期，
此时访问 `character.uid` 会触发懒加载，在 greenlet 之外直接抛 MissingGreenlet。
"""

from __future__ import annotations

import time
import asyncio
from typing import Any

from nonebot import logger

from ..api import SklandAPI
from ..config import config
from ..schemas import CRED

# 与 matcher.py 的顺序一致
TOPICS: tuple[tuple[str, str], ...] = (
    ("傀影与猩红孤钻", "rogue_1"),
    ("水月与深蓝之树", "rogue_2"),
    ("探索者的银凇止境", "rogue_3"),
    ("萨卡兹的无终奇语", "rogue_4"),
    ("岁的界园志异", "rogue_5"),
    ("沉沦者的黑流树海", "rogue_6"),
)

_cache: dict[tuple[str, str], tuple[float, list[dict[str, Any]]]] = {}
_semaphore = asyncio.Semaphore(4)


def _row(name: str, data) -> dict[str, Any]:
    history = data.history
    career = data.career
    medal = history.medal
    endings = len(getattr(career.clearInfo, "endings", []) or [])
    return {
        "name": name,
        "bp": history.bpLevel,
        "endings": endings,
        # 注意别叫 items：Jinja 里 r.items 会解析成 dict.items 方法
        "relics": career.relic,
        "medals": f"{medal.current} / {medal.count}",
        "medals_num": medal.current,
        "ingots": career.gold,
    }


async def _fetch_one(cred: CRED, uid: str, name: str, topic_id: str) -> dict[str, Any] | None:
    async with _semaphore:
        try:
            data = await SklandAPI.get_rogue(cred, uid, topic_id)
        except Exception as error:  # noqa: BLE001
            logger.debug(f"[skland] 肉鸽主题 {name} 拉取失败：{error}")
            return None
    try:
        return _row(name, data)
    except Exception as error:  # noqa: BLE001
        logger.debug(f"[skland] 肉鸽主题 {name} 数据解析失败：{error}")
        return None


async def get_rogue_rows(
    cred_value: str, cred_token: str, user_id: str | None, uid: str
) -> list[dict[str, Any]]:
    """获取 6 个主题的汇总行；全部失败时返回空列表（卡片会隐藏该区块）。

    Args:
        cred_value: 森空岛 cred。
        cred_token: cred 对应的 token（参与签名）。
        user_id: 森空岛账号 ID（接口要求作为 targetUserId 传参，缺了会全部失败）。
        uid: 游戏角色 uid。
    """
    if not config.rogue_panel_enabled:
        return []

    key = (str(uid), str(cred_value))
    now = time.monotonic()
    cached = _cache.get(key)
    if cached and now - cached[0] < config.rogue_panel_ttl:
        return cached[1]

    cred = CRED(cred=cred_value, token=cred_token, userId=user_id)
    results = await asyncio.gather(
        *(_fetch_one(cred, str(uid), name, topic_id) for name, topic_id in TOPICS)
    )
    rows = [row for row in results if row is not None]
    if rows:
        _cache[key] = (now, rows)
    else:
        logger.warning(
            f"[skland] 集成战略 6 个主题全部拉取失败（uid={uid}, userId={user_id}），"
            "档案卡将省略该区块；可用 /skland rogue 单独排查"
        )
    return rows


def clear_cache() -> None:
    _cache.clear()
