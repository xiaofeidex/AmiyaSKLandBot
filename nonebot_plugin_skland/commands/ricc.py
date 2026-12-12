"""Private operator controls. Configuration and role selection never come from QQ."""

import secrets
from datetime import datetime

from nonebot import logger

from ..config import config
from ..ricc import store
from ..extras import RICC_ADMIN_HELP
from ..api.ricc import ChannelError
from ..ricc.service import CN, now, runtime, configured

LABELS = {"held": "超限暂停", "uncertain": "回执不明", "failed": "失败"}
_confirmation: tuple[str, int, str, dict[int, str]] | None = None


async def _review(args: list[str]) -> str:
    global _confirmation
    action, *target = args
    if action == "确认":
        pending = _confirmation
        if not pending or target != [pending[0]] or pending[1] < now():
            return "确认码无效或已过期，请重新操作。"
        _confirmation = None
        if not await store.decide(pending[2], pending[3]):
            return "待处理任务已变化，请重新核对。"
        return f"已处理 {len(pending[3])} 条。补发仅在开启播报且非静默时执行。"

    jobs = await store.pending()
    if action == "待处理":
        if not jobs:
            return "没有待处理任务。"
        page = int(target[0]) if target and target[0].isdecimal() and len(target[0]) <= 6 else 1
        pages = (len(jobs) + 9) // 10
        if not 1 <= page <= pages:
            return f"可查看 1～{pages} 页。"
        lines = [f"待处理 {len(jobs)} 条，{page}/{pages} 页"]
        for job in jobs[(page - 1) * 10 : page * 10]:
            part = "语音" if job.part == "voice" else "图片"
            lines.append(f"#{job.id} 群 {job.group_id} {part} · {LABELS[job.status]}")
        return "\n".join(lines)
    if len(target) == 1:
        jobs = [job for job in jobs if str(job.id) == target[0].lstrip("#")]
    elif len(target) == 2 and target[0] == "群" and action in {"补发", "跳过"}:
        # Unknown receipts must always be reconciled one at a time.
        jobs = [job for job in jobs if job.group_id == target[1] and job.status == "held"]
    else:
        return "示例：/动态管理 补发 12 或 /动态管理 跳过 群 123456"
    if not jobs or (action == "确认已发" and jobs[0].status != "uncertain"):
        return "没有匹配的待处理任务。整批处理只包含超限暂停的任务。"
    code = secrets.token_hex(3)
    _confirmation = code, now() + 120, action, {j.id: j.status for j in jobs}
    warning = "注意，可能重复发送。" if jobs[0].status == "uncertain" and action == "补发" else ""
    return f"群 {jobs[0].group_id} 将{action} {len(jobs)} 条。{warning}两分钟内私聊 /动态管理 确认 {code}"


async def _run(args: list[str]) -> str:
    state = await store.state()
    if not args or args == ["状态"]:
        last = datetime.fromtimestamp(state.synced, CN).strftime("%m-%d %H:%M") if state.synced else "无"
        status = "已开启" if state.active else "已暂停"
        check = "通过" if state.verified else "未通过"
        renewed = "通过" if state.renewed else "未验证"
        tested = "已试发" if state.tested else "未试发"
        return (
            f"动态播报{status} · {len(set(config.ricc_groups))} 个正式群\n"
            f"读取{check} · 到期恢复{renewed} · {tested}\n最近同步 {last}（北京时间）\n{RICC_ADMIN_HELP}"
        )
    if args == ["暂停"]:
        await store.save(active=False)
        return "播报已暂停，已验证的采集继续运行。"
    if args == ["验证"]:
        posts = await runtime.sync(manual=True)
        status = "已通过到期恢复验证" if (await store.state()).renewed else "等待频道会话到期后自动验证续期"
        return f"读取成功，共 {len(posts)} 条。{status}。"
    if args[0] in {"待处理", "补发", "跳过", "确认已发", "确认"}:
        return await _review(args)
    if args not in (["试发"], ["试发", "音乐"], ["开启"]):
        return RICC_ADMIN_HELP
    if not state.verified:
        return "请先执行 /动态管理 验证。"
    if args[0] == "试发":
        return await runtime.trial(len(args) == 2)
    if not config.ricc_groups:
        return "请在服务器配置正式群。"
    if not state.renewed or state.tested != config.ricc_test_group:
        return "尚未完成到期自动恢复验证或测试群试发，正式播报未开启。"
    await runtime.sync(enable=True)
    return "播报已开启。首次启用的群不补发历史动态。"


async def manage(text: str) -> str:
    if not configured():
        return "请检查服务器的机器人、管理员、采集 UID 和群配置，测试群必须与正式群分开。"
    if runtime.lock.locked():
        return "正在处理上一项任务，请稍后重试。"
    async with runtime.lock:
        try:
            await runtime.prepare()
            return await _run(text.split())
        except ChannelError as error:
            return f"频道同步失败，{error}。"
        except Exception as error:
            logger.error(f"[RICC] 管理操作失败（{type(error).__name__}）")
            return "操作未完成，请检查数据库迁移、服务器配置及日志。"
