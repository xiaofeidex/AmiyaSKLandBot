"""Persistent outbox. No database transaction crosses HTTP, rendering or QQ I/O."""

import json
import time
from dataclasses import dataclass
from collections import defaultdict

from sqlalchemy import func, select, update
from nonebot.compat import model_dump, type_validate_json
from nonebot_plugin_orm import get_session

from .content import Post
from ..config import config
from ..model import RiccPost, RiccState
from ..model import RiccDelivery as Job

FINAL = ("sent", "skipped")
PENDING = ("held", "failed", "uncertain")
READY = ("queued", "approved")


async def state() -> RiccState:
    async with get_session() as db:
        item = await db.get(RiccState, 1)
        if item is None:
            item = RiccState(id=1)
            db.add(item)
            await db.commit()
            await db.refresh(item)
        db.expunge(item)
        return item


async def save(**fields) -> None:
    async with get_session() as db:
        await db.execute(update(RiccState).where(RiccState.id == 1).values(**fields))
        await db.commit()


async def reconcile() -> None:
    """A crash after sending but before recording a receipt must not replay the message."""
    async with get_session() as db:
        current = await db.get(RiccState, 1)
        if not current:
            return
        valid = set(config.ricc_groups)
        current.groups = json.dumps(sorted(valid.intersection(json.loads(current.groups))))
        await db.execute(update(Job).where(Job.status == "sending").values(status="uncertain"))
        await db.execute(
            update(Job).where(Job.group_id.not_in(valid), Job.status.not_in(FINAL)).values(status="skipped")
        )
        if current.tested != config.ricc_test_group:
            current.tested = ""
            current.active = False
        await db.commit()


async def ingest(posts: list[Post], identity: str, renewed: bool, now: int, *, enable: bool = False) -> int:
    """Commit the complete snapshot and its fan-out together. Never remove a post for a missing page."""
    if not posts:
        raise ValueError("空快照")
    groups = set(config.ricc_groups)
    async with get_session() as db:
        current = await db.get(RiccState, 1)
        if not current:
            raise RuntimeError("未初始化")
        if current.identity != identity:
            current.renewed = current.active = False
            current.tested = ""
            current.groups = "[]"
            await db.execute(update(Job).where(Job.status.not_in(FINAL)).values(status="skipped"))
        current.identity = identity
        current.verified = True
        current.renewed = current.renewed or renewed
        current.synced = now
        # A new group never gets old posts. During initial validation there is no fan-out.
        eligible = groups.intersection(json.loads(current.groups))
        known = set((await db.scalars(select(RiccPost.post_id))).all())
        fresh = [p for p in {p.id: p for p in posts}.values() if p.id not in known]
        db.add_all(
            RiccPost(post_id=p.id, payload=json.dumps(model_dump(p), ensure_ascii=False), seen=now) for p in fresh
        )
        await db.flush()
        for group in sorted(eligible):
            for post in reversed(fresh):
                db.add(Job(group_id=group, post_id=post.id, status="queued", updated=now))
        if enable:
            if not current.renewed or not current.tested or current.tested != config.ricc_test_group:
                raise ValueError("验证未完成")
            current.active = True
        if current.active:
            current.groups = json.dumps(sorted(groups))
        await db.flush()
        await _hold_backlogs(db)
        await db.commit()
        return len(fresh)


async def _hold_backlogs(db) -> None:
    grouped = defaultdict(list)
    rows = await db.scalars(select(Job).where(Job.status.in_(["queued", "held"])))
    for row in rows:
        grouped[row.group_id].append(row)
    for jobs in grouped.values():
        if len(jobs) > config.ricc_backlog_limit or any(j.status == "held" for j in jobs):
            for job in jobs:
                job.status = "held"


@dataclass(frozen=True)
class Task:
    id: int
    group: str
    part: str
    post: Post


async def due_tasks(now: int) -> list[Task]:
    """Pick at most one new post per group. Pending voice previews have priority."""
    async with get_session() as db:
        recent = dict((await db.execute(select(Job.group_id, func.max(Job.card_at)).group_by(Job.group_id))).all())
        selected: dict[str, Task] = {}
        rows = await db.execute(
            select(Job, RiccPost.payload)
            .join(RiccPost, RiccPost.post_id == Job.post_id)
            .where(Job.status.in_(READY), Job.group_id.in_(config.ricc_groups), Job.due <= now)
            .order_by(Job.part.desc(), Job.id)
        )
        for job, payload in rows:
            if job.group_id in selected:
                continue
            if job.part == "card" and now - recent.get(job.group_id, 0) < 60:
                continue
            selected[job.group_id] = Task(job.id, job.group_id, job.part, type_validate_json(Post, payload))
        return list(selected.values())


async def claim(task: Task) -> bool:
    async with get_session() as db:
        result = await db.execute(
            update(Job)
            .where(Job.id == task.id, Job.status.in_(READY), Job.part == task.part)
            .values(status="sending", updated=int(time.time()))
        )
        await db.commit()
        return result.rowcount == 1


def acknowledge(job: Job, music: bool, now: int) -> None:
    job.updated = now
    job.attempts = job.due = 0
    if job.part == "card":
        job.card_at = now
        if music:
            job.part = "voice"
            job.status = "approved"
            return
    job.status = "sent"


async def record(task: Task, outcome: str, now: int) -> None:
    async with get_session() as db:
        job = await db.get(Job, task.id)
        if not job or job.part != task.part or job.status not in (*READY, "sending"):
            return
        job.updated = now
        if outcome == "ok":
            acknowledge(job, task.post.type == "music", now)
        elif outcome == "retry":
            job.attempts += 1
            job.due = now + 60 * job.attempts
            if job.attempts >= 3:
                job.status = "failed"
            elif job.status == "sending":
                job.status = "approved"
        elif outcome == "offline":
            job.status = "approved"
        elif outcome == "unknown":
            job.status = "uncertain"
        else:
            raise ValueError("未知回执")
        await db.commit()


async def pending() -> list[Job]:
    async with get_session() as db:
        return list(
            await db.scalars(
                select(Job).where(Job.status.in_(PENDING), Job.group_id.in_(config.ricc_groups)).order_by(Job.id)
            )
        )


async def decide(action: str, ids: dict[int, str]) -> bool:
    async with get_session() as db:
        rows = (
            await db.execute(
                select(Job, RiccPost.payload)
                .join(RiccPost, RiccPost.post_id == Job.post_id)
                .where(Job.id.in_(ids), Job.status.in_(PENDING), Job.group_id.in_(config.ricc_groups))
            )
        ).all()
        if not ids or {job.id: job.status for job, _ in rows} != ids:
            return False
        for job, payload in rows:
            if action == "补发":
                job.status = "approved"
                job.attempts = job.due = 0
            elif action == "跳过":
                job.status = "skipped"
            elif action == "确认已发" and job.status == "uncertain":
                acknowledge(job, type_validate_json(Post, payload).type == "music", int(time.time()))
            else:
                return False
        await db.commit()
        return True
