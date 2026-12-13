"""History index: ordering, titles and the group command surface."""

from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from nonebot_plugin_skland.commands import ricc_history as command
from nonebot_plugin_skland.model import RiccPost
from nonebot_plugin_skland.ricc import history
from nonebot_plugin_skland.ricc.content import Person, Post


def payload(post_id: str, content: str = "内容", kind: str = "text", title: str | None = None) -> str:
    return Post(
        id=post_id,
        type=kind,
        author=Person(name="作者"),
        content=content,
        assets=[],
        title=title,
    ).model_dump_json()


@pytest_asyncio.fixture
async def sessions(monkeypatch, tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///" + (tmp_path / "history.db").as_posix())
    async with engine.begin() as con:
        await con.run_sync(RiccPost.__table__.create)
    factory = async_sessionmaker(engine)
    monkeypatch.setattr(history, "get_session", factory)
    command._LAST_USED.clear()
    yield factory
    command._LAST_USED.clear()
    await engine.dispose()


async def add(factory, post_id: str, seen: int, **kwargs) -> None:
    async with factory() as db:
        db.add(RiccPost(post_id=post_id, payload=payload(post_id, **kwargs), seen=seen))
        await db.commit()


@pytest.mark.asyncio
async def test_order_follows_channel_batches(sessions):
    # First ingest: newest -> oldest inside one batch.
    await add(sessions, "a", 100)
    await add(sessions, "b", 100)
    await add(sessions, "c", 100)
    # Second ingest is later and becomes newer.
    await add(sessions, "d", 200)
    await add(sessions, "e", 200)

    posts = await history.load_posts(10)
    assert [post.id for post in posts] == ["d", "e", "a", "b", "c"]

    assert (await history.get_post(1)).id == "d"
    assert (await history.get_post(5)).id == "c"
    assert await history.get_post(0) is None
    assert await history.get_post(6) is None


def test_title_and_kind():
    text = Post(
        id="x",
        type="text",
        author=Person(name="A"),
        content="[c=#112233]你好[/c]:smile:世界",
        assets=[],
    )
    assert history.display_title(text) == "你好 世界"
    assert history.kind_label(text) == "文字"

    long_post = Post(id="y", type="pic", author=Person(name="A"), content="喵" * 80, assets=[])
    title = history.display_title(long_post)
    assert len(title) == 46 and title.endswith("…")
    assert history.kind_label(long_post) == "图文"

    music = Post(
        id="z",
        type="music",
        author=Person(name="A"),
        content="",
        assets=[],
        title="测试曲目",
    )
    assert history.display_title(music) == "测试曲目"
    assert history.kind_label(music) == "音乐"


class FakeMessage:
    def __init__(self, text: str | None = None, image: bytes | None = None) -> None:
        self.text_value = text
        self.image_value = image

    def text(self, value: str):
        return FakeMessage(text=value, image=self.image_value)

    def image(self, raw: bytes = b"", **kwargs):
        return FakeMessage(text=self.text_value, image=raw)

    async def send(self, **kwargs):
        sent.append(self)
        return self


sent: list[FakeMessage] = []


@pytest.fixture
def fake_messages(monkeypatch):
    sent.clear()
    monkeypatch.setattr(command, "UniMessage", FakeMessage())
    yield sent
    sent.clear()


class FakeEvent:
    group_id = 300

    def get_user_id(self) -> str:
        return "200"


@pytest.mark.asyncio
async def test_command_usage_cooldown_and_detail(sessions, fake_messages, monkeypatch):
    await add(sessions, "a", 100, content="第一条", title="标题一")

    async def fake_render(items):
        return b"list-image"

    monkeypatch.setattr(command, "render_history", fake_render)
    monkeypatch.setattr(command, "render", fake_render)

    await command.history_handler(None, FakeEvent(), "")  # usage
    assert "动态 历史" in fake_messages[-1].text_value

    await command.history_handler(None, FakeEvent(), "历史")  # list image
    assert fake_messages[-1].image_value == b"list-image"

    await command.history_handler(None, FakeEvent(), "历史")  # cooldown
    assert "操作太快" in fake_messages[-1].text_value

    command._LAST_USED.clear()
    await command.history_handler(None, FakeEvent(), "历史 2")  # out of range
    assert "编号超出范围" in fake_messages[-1].text_value

    command._LAST_USED.clear()
    await command.history_handler(None, FakeEvent(), "历史 1")  # detail
    assert fake_messages[-1].image_value == b"list-image"

class FakeAdapter:
    @staticmethod
    def get_name() -> str:
        return "OneBot V11"


class FakeBot:
    adapter = FakeAdapter()
    self_id = "100"


class PrivateEvent:
    message_type = "private"

    def get_user_id(self) -> str:
        return "200"


@pytest.mark.asyncio
async def test_history_access_rule(monkeypatch):
    from nonebot_plugin_skland.config import config
    from nonebot_plugin_skland.matcher import ricc_history_access

    monkeypatch.setattr(config, "ricc_enabled", True)
    monkeypatch.setattr(config, "ricc_bot_id", "100")
    monkeypatch.setattr(config, "ricc_groups", ["300"])
    monkeypatch.setattr(config, "ricc_test_group", "400")
    monkeypatch.setattr(config, "ricc_admin_id", "200")

    assert await ricc_history_access(FakeBot(), FakeEvent())
    assert not await ricc_history_access(FakeBot(), type("Other", (), {"group_id": 999})())
    assert await ricc_history_access(FakeBot(), PrivateEvent())
