"""Single-publisher RICC runtime. Both the scheduler and private commands use this lock."""

import json
import time
import asyncio
import hashlib
from datetime import datetime, timezone, timedelta

from nonebot import logger, get_bots
from nonebot.adapters import Bot
from nonebot.exception import ActionFailed
from nonebot_plugin_alconna import Target, UniMessage, SupportScope

from . import store
from .audio import preview
from .render import render
from .content import Post
from ..config import config
from ..api.ricc import Channel, ChannelError, AuthorizationError, lookup_source

CN = timezone(timedelta(hours=8))


def now() -> int:
    return int(time.time())


def quiet(timestamp: int) -> bool:
    hour = datetime.fromtimestamp(timestamp, CN).hour
    start, end = config.ricc_quiet_start, config.ricc_quiet_end
    return (hour - start) % 24 < (end - start) % 24


def configured() -> bool:
    ids = (
        config.ricc_bot_id,
        config.ricc_admin_id,
        config.ricc_source_uid,
        config.ricc_test_group,
        *config.ricc_groups,
    )
    return (
        config.ricc_enabled
        and all(i.isascii() and i.isdecimal() and not i.startswith("0") and len(i) <= 32 for i in ids)
        and config.ricc_test_group not in config.ricc_groups
    )


def publisher() -> Bot | None:
    bot = get_bots().get(config.ricc_bot_id)
    if bot and bot.adapter.get_name() == "OneBot V11":
        return bot
    return None


async def send(bot: Bot, group: str, part: str, data: bytes, *, trial: bool = False) -> None:
    if (
        not configured()
        or bot is not publisher()
        or (group != config.ricc_test_group if trial else group not in config.ricc_groups)
        or quiet(now())
    ):
        raise NotReady
    message = (
        UniMessage.voice(raw=data, mimetype="audio/mpeg", name="preview.mp3")
        if part == "voice"
        else UniMessage.image(raw=data, mimetype="image/png")
    )
    target = Target.group(group, SupportScope.qq_client)
    receipt = await asyncio.wait_for(target.send(message, bot=bot, fallback=False), timeout=45)
    if not receipt.msg_ids or not any(isinstance(x, dict) and x.get("message_id") for x in receipt.msg_ids):
        raise RuntimeError("缺少消息回执")


class NotReady(Exception):
    """Nothing was sent, retry on a later tick."""


async def material(post: Post, part: str) -> bytes:
    return await asyncio.wait_for(preview(post) if part == "voice" else render(post), timeout=180)


class Publisher:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.channel = Channel()
        self._started = False
        self._next = 0
        self._failures = 0
        self._alert_after = 0
        self._sync_error = ""

    async def prepare(self) -> None:
        if not self._started:
            await store.state()
            await store.reconcile()
            self._started = True

    async def sync(self, *, manual: bool = False, enable: bool = False) -> list[Post]:
        before = await store.state()
        self._next = now() + config.ricc_interval
        try:
            source = await lookup_source(config.ricc_source_uid)
            identity = hashlib.sha256(
                f"{source.identity}/{config.ricc_bot_id}/{config.ricc_admin_id}".encode()
            ).hexdigest()
            if before.identity and identity != before.identity and not manual:
                raise AuthorizationError("绑定或发送身份变化，请重新验证")
            posts, renewed = await asyncio.wait_for(self.channel.read(source), 120)
            if await lookup_source(config.ricc_source_uid) != source:
                raise AuthorizationError("同步期间绑定发生变化，请重新验证")
            await store.ingest(posts, identity, renewed, now(), enable=enable)
        except AuthorizationError as error:
            self.channel.clear()
            self._sync_error = str(error)
            await store.save(verified=False, active=False, renewed=False, tested="")
            raise
        except Exception as error:
            self._failures += 1
            msg = str(error) if isinstance(error, ChannelError) else f"同步未完成（{type(error).__name__}）"
            if self._failures >= 3:
                self._sync_error = msg
            raise ChannelError(msg) from None
        self._failures = 0
        self._sync_error = ""
        return posts

    async def trial(self, music: bool) -> str:
        if quiet(now()):
            return "当前为静默时段，试发请在白天进行。"
        posts = await self.sync()
        post = next((p for p in posts if p.type == "music"), None) if music else posts[0]
        if not post:
            return "频道内没有音乐动态。"
        bot = publisher()
        if not bot:
            return "指定机器人未在线。"
        for part in ["card", "voice"] if post.type == "music" else ["card"]:
            try:
                data = await material(post, part)
                await send(bot, config.ricc_test_group, part, data, trial=True)
            except Exception as exc:
                logger.warning(f"[RICC] 试发 {part} 未确认，{type(exc).__name__}")
                return ("卡片已发，试听" if part == "voice" else "卡片") + "试发未确认，请核对测试群。"
        await store.save(tested=config.ricc_test_group)
        return "测试群已返回发送回执，请检查实际效果。"

    async def deliver(self) -> None:
        bot = publisher()
        if not bot or quiet(now()):
            return
        # Tasks are per destination. Cache files are shared across groups.
        for task in await store.due_tasks(now()):
            if quiet(now()) or bot is not publisher():
                break
            try:
                data = await material(task.post, task.part)
            except Exception as exc:
                logger.warning(f"[RICC] #{task.id} {task.part} 素材处理失败，{type(exc).__name__}")
                await store.record(task, "retry", now())
                continue
            if not await store.claim(task):
                continue
            try:
                await send(bot, task.group, task.part, data)
            except NotReady:
                await store.record(task, "offline", now())
            except ActionFailed:
                await store.record(task, "retry", now())
            except Exception:
                await store.record(task, "unknown", now())
            else:
                await store.record(task, "ok", now())

    async def alerts(self) -> None:
        state = await store.state()
        prior = json.loads(state.alerts)
        problems: dict[str, str] = {}
        if self._sync_error:
            problems["sync"] = self._sync_error
        elif not state.verified and "sync" in prior:
            problems["sync"] = prior["sync"]
        for task in await store.pending():
            if task.status == "held":
                problems[f"held/{task.group_id}"] = f"群 {task.group_id} 积压超限，已暂停自动补发"
            else:
                detail = "发送结果不明" if task.status == "uncertain" else "处理连续失败"
                part = "语音" if task.part == "voice" else "图片"
                problems[str(task.id)] = f"群 {task.group_id} #{task.id} {part}{detail}"
        notified = {k: v for k, v in prior.items() if problems.get(k) == v}
        new = {k: v for k, v in problems.items() if k not in notified}
        bot = publisher()
        if bot and new and now() >= self._alert_after:
            batch = dict(list(new.items())[:10])
            text = "【动态管理】\n" + "\n".join(batch.values()) + "\n请私聊 /动态管理 待处理 或 /动态管理 验证"
            try:
                target = Target.user(config.ricc_admin_id, SupportScope.qq_client)
                await asyncio.wait_for(target.send(UniMessage.text(text), bot=bot), 20)
            except Exception as exc:
                logger.warning(f"[RICC] 管理员提醒未送达，{type(exc).__name__}")
                self._alert_after = now() + 300
            else:
                notified.update(batch)
        if prior != notified:
            await store.save(alerts=json.dumps(notified, ensure_ascii=False))

    async def tick(self) -> None:
        if not configured() or self.lock.locked():
            return
        async with self.lock:
            await self.prepare()
            state = await store.state()
            if state.verified and now() >= self._next:
                try:
                    await self.sync()
                except ChannelError as error:
                    logger.warning(f"[RICC] {error}")
                state = await store.state()
            if state.verified and state.active and state.renewed and state.tested == config.ricc_test_group:
                await self.deliver()
            await self.alerts()


runtime = Publisher()
