"""Group-facing read-only history for the RICC channel."""

from __future__ import annotations

import time

from nonebot import logger
from nonebot.adapters import Bot, Event
from nonebot_plugin_alconna import UniMessage

from ..ricc import history
from ..ricc.render import render, render_history

LIST_LIMIT = history.DEFAULT_LIMIT
COOLDOWN = 20.0
_LAST_USED: dict[str, float] = {}

USAGE = "发送「动态 历史」查看最近 10 条，发送「动态 历史 编号」查看对应动态。"


def _key(event: Event) -> str:
    group_id = getattr(event, "group_id", None)
    if group_id is not None:
        return f"group:{group_id}"
    return f"private:{event.get_user_id()}"


def _cooldown_left(event: Event) -> int:
    last = _LAST_USED.get(_key(event), 0.0)
    return max(0, int(COOLDOWN - (time.monotonic() - last)))


def _mark_used(event: Event) -> None:
    _LAST_USED[_key(event)] = time.monotonic()


def _text_list(items: list[history.HistoryItem]) -> str:
    lines = [f"最新动态（共 {len(items)} 条）"]
    for item in items:
        lines.append(f"{item.index:02d} [{item.kind}] {item.title} · {item.author}")
    lines.append(USAGE)
    return "\n".join(lines)


async def _send_list() -> None:
    posts = await history.load_posts(LIST_LIMIT)
    if not posts:
        await UniMessage.text("还没有采集到动态，请管理员先执行一次「动态管理 验证」。").send(reply_to=True)
        return
    items = [history.to_item(post, index) for index, post in enumerate(posts, start=1)]
    try:
        image = await render_history(items)
    except Exception as error:  # noqa: BLE001
        logger.warning(f"[RICC] 历史列表渲染失败，改用文字：{type(error).__name__}")
        await UniMessage.text(_text_list(items)).send(reply_to=True)
        return
    await UniMessage.image(raw=image).text(f"\n{USAGE}").send(reply_to=True)


async def _send_detail(index: int) -> None:
    post = await history.get_post(index)
    if post is None:
        await UniMessage.text(f"编号超出范围，请发送「动态 历史」查看 1-{LIST_LIMIT} 号。").send(reply_to=True)
        return
    try:
        image = await render(post)
    except Exception as error:  # noqa: BLE001
        logger.warning(f"[RICC] 历史第 {index} 条渲染失败：{type(error).__name__}")
        await UniMessage.text(f"第 {index} 条动态渲染失败，可能原图已失效。").send(reply_to=True)
        return
    await UniMessage.image(raw=image).text(
        f"\n第 {index} 条 · {history.kind_label(post)} · {history.display_title(post)}"
    ).send(reply_to=True)


async def history_handler(bot: Bot, event: Event, args: str) -> None:
    """Parse `历史` / `历史 <编号>` and answer with a list image or one card."""
    tokens = args.split()
    if not tokens or tokens[0] != "历史" or len(tokens) > 2:
        await UniMessage.text(USAGE).send(reply_to=True)
        return
    if len(tokens) == 2 and not (tokens[1].isdecimal() and len(tokens[1]) <= 3):
        await UniMessage.text(USAGE).send(reply_to=True)
        return
    left = _cooldown_left(event)
    if left > 0:
        await UniMessage.text(f"操作太快，请 {left} 秒后再试。").send(reply_to=True)
        return
    _mark_used(event)
    try:
        if len(tokens) == 2:
            await _send_detail(int(tokens[1]))
        else:
            await _send_list()
    except Exception as error:  # noqa: BLE001
        logger.error(f"[RICC] 历史查询失败（{type(error).__name__}）")
        await UniMessage.text("查询未完成，请稍后再试。").send(reply_to=True)
