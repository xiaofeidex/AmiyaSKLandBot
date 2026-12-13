"""Group-facing history index built from the stored channel snapshot.

Ordering relies on SQLite rowids: every ingest inserts the channel's posts in
channel order (newest first), so ``seen DESC, rowid ASC`` reproduces the channel
order without an extra column or migration.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from sqlalchemy import literal_column, select
from nonebot_plugin_orm import get_session

from .content import Post
from ..model import RiccPost

MARKUP = re.compile(r"(\[c=#[0-9a-fA-F]{6}\]|\[/c\]|:[\w-]{1,64}:)")
KIND_LABELS = {"text": "文字", "pic": "图文", "music": "音乐"}
DEFAULT_LIMIT = 10


@dataclass(frozen=True)
class HistoryItem:
    index: int
    title: str
    kind: str
    author: str


def display_title(post: Post, limit: int = 46) -> str:
    """Music uses its song title; other posts use the copy, falling back to title."""
    raw = (post.title or "") if post.type == "music" else (post.content or post.title or "")
    text = MARKUP.sub(" ", raw)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        text = "（无标题动态）"
    return text if len(text) <= limit else text[: limit - 1] + "…"


def kind_label(post: Post) -> str:
    return KIND_LABELS.get(post.type, post.type)


def to_item(post: Post, index: int) -> HistoryItem:
    return HistoryItem(index=index, title=display_title(post), kind=kind_label(post), author=post.author.name)


async def load_posts(limit: int = DEFAULT_LIMIT) -> list[Post]:
    """Newest first, matching the channel's own order."""
    async with get_session() as db:
        rows = (
            (
                await db.execute(
                    select(RiccPost)
                    .order_by(RiccPost.seen.desc(), literal_column("rowid").asc())
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
    return [Post(**json.loads(row.payload)) for row in rows]


async def get_post(index: int) -> Post | None:
    if index < 1:
        return None
    posts = await load_posts(index)
    return posts[index - 1] if index <= len(posts) else None
