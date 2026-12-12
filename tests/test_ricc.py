import asyncio
import importlib
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
import nonebot
import sqlalchemy as sa
import pytest_asyncio
from alembic.operations import Operations
from alembic.migration import MigrationContext
from nonebot.exception import ActionFailed
from nonebot.adapters.onebot.v11 import Adapter, Bot
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from nonebot_plugin_skland import model
from nonebot_plugin_skland.api import ricc as api
from nonebot_plugin_skland.config import config
from nonebot_plugin_skland.commands import ricc as commands
from nonebot_plugin_skland.matcher import ricc_admin
from nonebot_plugin_skland.ricc import service, store, render
from nonebot_plugin_skland.ricc.content import normalize

MIGRATION = "nonebot_plugin_skland.migrations.fd3a51c984b2_ricc"
DAY = int(datetime(2026, 12, 13, 8, tzinfo=service.CN).timestamp())
RAW = {
    "id": "first",
    "type": "text",
    "content": "news",
    "assets": [],
    "author": {"name": "Operator", "avatar": "image"},
}
SOURCE = api.Source("bound", "400", "fixture")


def post(pid, kind="text"):
    return normalize({**RAW, "id": str(pid), "type": kind}, {})


def migrate(connection):
    with Operations.context(MigrationContext.configure(connection)):
        importlib.import_module(MIGRATION).upgrade()


@pytest_asyncio.fixture
async def scenario(monkeypatch, tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///" + (tmp_path / "isolated.db").as_posix())
    async with engine.begin() as con:
        await con.run_sync(migrate)
        for table in [model.SkUser.__table__, model.Character.__table__]:
            await con.run_sync(table.create)
    sessions = async_sessionmaker(engine)
    monkeypatch.setattr(api, "get_session", sessions)
    monkeypatch.setattr(store, "get_session", sessions)
    for key, val in {
        "bot_id": "100",
        "admin_id": "200",
        "source_uid": "400",
        "test_group": "300",
        "groups": ["500", "600"],
        "enabled": True,
        "interval": 900,
    }.items():
        monkeypatch.setattr(config, "ricc_" + key, val)
    pub = service.Publisher()
    clock = [DAY]
    monkeypatch.setattr(service, "now", lambda: clock[0])
    monkeypatch.setattr(commands, "now", lambda: clock[0])
    monkeypatch.setattr(commands, "runtime", pub)
    monkeypatch.setattr(commands, "_confirmation", None)
    monkeypatch.setattr(service, "lookup_source", AsyncMock(return_value=SOURCE))
    adapter = nonebot.get_adapter(Adapter)
    bot = Bot(adapter, "100")
    calls = []

    async def mock_call(_bot, endpoint, **kwargs):
        calls.append((endpoint, kwargs))
        return {"message_id": len(calls)}

    monkeypatch.setattr(adapter, "_call_api", mock_call)
    monkeypatch.setattr(service, "get_bots", lambda: {"100": bot})
    monkeypatch.setattr(service, "material", AsyncMock(return_value=b"mock"))
    pub.channel.read = AsyncMock(return_value=([post(1)], False))
    await pub.prepare()
    yield SimpleNamespace(pub=pub, time=clock, db=sessions, bot=bot, calls=calls)
    await engine.dispose()


async def activate(s):
    assert "成功" in await commands.manage("验证")
    assert "未开启" in await commands.manage("开启")
    assert "回执" in await commands.manage("试发")
    assert s.calls[-1][1]["group_id"] == 300
    assert "未开启" in await commands.manage("开启")
    s.pub.channel.read.return_value = ([post(1)], True)
    s.time[0] += 900
    await s.pub.tick()
    assert "已开启" in await commands.manage("开启")
    s.calls.clear()


async def jobs(s):
    async with s.db() as db:
        return list(await db.scalars(sa.select(store.Job).order_by(store.Job.id)))


def test_migration_rollback():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as con:
        migrate(con)
        assert len(sa.inspect(con).get_table_names()) == 3
        with Operations.context(MigrationContext.configure(con)):
            importlib.import_module(MIGRATION).downgrade()
        assert not sa.inspect(con).get_table_names()


def test_content_and_assets():
    raw = {**RAW, "content": "[c=#112233]text[/c]:icon:<script>alert(1)</script>", "isFavorited": True, "isNew": True}
    p = normalize(raw, {"icon": "face", "unused": "omit"})
    assert p.images() == ["image", "face"]
    html = render.build_html(p, {"image": "self", "face": "emoji"})
    assert "<script>" not in html
    assert "color:#112233" in html
    assert 'src="emoji"' in html
    assert "isNew" not in p.model_dump_json()
    assert "isFavorited" not in p.model_dump_json()
    assert render.variant(render.CDN + "imports/post-image/v1/a.png").endswith("a-h1440.png")
    for link in ["file:///etc/passwd", "https://invalid/1.png", render.CDN + "avatars/../photo.png"]:
        with pytest.raises(ValueError, match="图片"):
            render.variant(link)
    with pytest.raises(ValueError, match="完整"):
        post("broken", "pic").images()


@pytest.mark.asyncio
async def test_authentication_and_pages(monkeypatch):
    channel = api.Channel()
    grant = AsyncMock(return_value="grant")
    monkeypatch.setattr(api.SklandLoginAPI, "get_grant_code", grant)
    monkeypatch.setattr(api.SklandLoginAPI, "get_role_token_by_uid", AsyncMock(return_value="role"))

    def endpoint(req):
        assert req.url.host == "ak-webview.hypergryph.com"
        if req.url.path.endswith("/auth/token"):
            assert "authorization" not in req.headers
            data = {"accessToken": "session", "expiresIn": 60, "uid": "400"}
        else:
            assert req.headers["authorization"] == "Bearer session"
            if req.url.path.endswith("/emojis"):
                data = {"emojis": {}}
            elif "cursor" not in req.url.params:
                data = {"posts": [RAW], "hasMore": True, "nextCursor": "q"}
            else:
                data = {"posts": [RAW, {**RAW, "id": "second"}], "hasMore": False}
        return httpx.Response(200, json={"code": 0, "data": data})

    real = httpx.AsyncClient
    monkeypatch.setattr(api.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(endpoint), **kw))
    posts, renewed = await channel.read(SOURCE)
    assert [p.id for p in posts] == ["first", "second"]
    assert not renewed
    assert grant.await_count == 1
    assert not (await channel.read(SOURCE))[1]
    channel._expires = 0.001
    assert (await channel.read(SOURCE))[1]
    assert grant.await_count == 2
    channel._request = AsyncMock(
        side_effect=[{"emojis": {}}, *([{"posts": [RAW], "hasMore": True, "nextCursor": "q"}] * 2)]
    )
    with pytest.raises(api.ChannelError, match="游标"):
        await channel.read(SOURCE)


@pytest.mark.asyncio
async def test_exact_uid_only(scenario):
    with pytest.raises(api.AuthorizationError, match="未绑定"):
        await api.lookup_source("400")
    for i in range(1, 3):
        async with scenario.db() as db:
            user = model.SkUser(owner_id=i, skland_user_id=str(i), cred="c", cred_token="t", access_token="x")
            db.add(user)
            await db.flush()
            db.add(
                model.Character(
                    account_id=user.id,
                    uid="400",
                    role_id="400",
                    channel_master_id="1",
                    server_name="test",
                    app_code="arknights",
                    nickname="abc",
                    level=1,
                )
            )
            await db.commit()
        if i == 1:
            assert (await api.lookup_source("400")).uid == "400"
    with pytest.raises(api.AuthorizationError, match="多条匹配"):
        await api.lookup_source("400")


@pytest.mark.asyncio
async def test_access_and_scope(scenario, monkeypatch):
    s = scenario
    e = SimpleNamespace(message_type="private", get_user_id=lambda: "200")
    assert await ricc_admin(s.bot, e)
    e.message_type = "group"
    assert not await ricc_admin(s.bot, e)
    e.message_type = "private"
    e.get_user_id = lambda: "201"
    assert not await ricc_admin(s.bot, e)
    assert not await ricc_admin(Bot(s.bot.adapter, "199"), e)
    assert "账号" not in await commands.manage("账号 001")
    assert config.ricc_source_uid == "400"
    with pytest.raises(service.NotReady):
        await service.send(s.bot, "999", "card", b"data")
    monkeypatch.setattr(config, "ricc_enabled", False)
    assert not service.configured()
    await s.pub.tick()
    assert not s.calls


@pytest.mark.asyncio
async def test_real_adapter_quiet_and_baseline(scenario, monkeypatch):
    s = scenario
    await activate(s)
    assert not await jobs(s)
    monkeypatch.setattr(config, "ricc_groups", ["500", "600", "700"])
    s.time[0] = DAY + 86400 - 1
    s.pub.channel.read.return_value = ([post(2), post(2), post(1)], False)
    await s.pub.tick()
    assert not s.calls
    assert [j.group_id for j in await jobs(s)] == ["500", "600"]
    s.time[0] += 1
    await s.pub.tick()
    assert len(s.calls) == 2
    assert all(c[1]["message"][0].type == "image" for c in s.calls)
    s.time[0] += 900
    s.pub.channel.read.return_value = ([post(1), post(2), post(3)], False)
    await s.pub.tick()
    assert len(s.calls) == 5
    assert len(await jobs(s)) == 5
    assert "暂停" in await commands.manage("暂停")
    s.time[0] += 900
    s.pub.channel.read.return_value = ([post(4)], False)
    await s.pub.tick()
    assert len(s.calls) == 5
    assert len(await jobs(s)) == 8
    assert not (await store.state()).active


@pytest.mark.asyncio
async def test_long_backlog_and_manual_approval(scenario):
    s = scenario
    await activate(s)
    s.pub.channel.read.return_value = ([post(i) for i in range(1, 6)], False)
    s.time[0] += 900
    await s.pub.tick()
    assert len(await store.pending()) == 8
    assert s.calls[0][1]["user_id"] == 200
    await s.pub.tick()
    assert len(s.calls) == 1
    assert "超限" in await commands.manage("待处理")
    token = (await commands.manage("补发 群 500")).split()[-1]
    assert "无效" in await commands.manage("确认 wrong")
    assert "4 条" in await commands.manage("确认 " + token)
    assert "无效" in await commands.manage("确认 " + token)
    for delta in [0, 15, 45, 60, 60]:
        s.time[0] += delta
        await s.pub.tick()
    assert len(s.calls) == 5
    assert all(x[1]["group_id"] == 500 for x in s.calls[1:])
    assert len(await store.pending()) == 4


@pytest.mark.asyncio
async def test_voice_retry_does_not_replay_card(scenario, monkeypatch):
    s = scenario
    await activate(s)
    s.pub.channel.read.return_value = ([post(2, "music")], False)
    s.time[0] += 900
    await s.pub.tick()
    assert [j.part for j in await jobs(s)] == ["voice", "voice"]
    real = service.send

    async def reject_first(bot, group, part, data):
        if group == "500":
            raise ActionFailed("OneBot V11")
        await real(bot, group, part, data)

    monkeypatch.setattr(service, "send", reject_first)
    await s.pub.tick()
    assert [j.status for j in await jobs(s)] == ["approved", "sent"]
    monkeypatch.setattr(service, "send", real)
    s.time[0] += 60
    await s.pub.tick()
    assert [x[1]["message"][0].type for x in s.calls] == ["image", "image", "record", "record"]
    assert all(j.status == "sent" for j in await jobs(s))


@pytest.mark.asyncio
async def test_crash_and_missing_receipt(scenario, monkeypatch):
    s = scenario
    await activate(s)
    s.pub.channel.read.return_value = ([post(2)], False)
    await s.pub.sync()
    tasks = await store.due_tasks(s.time[0])
    assert await store.claim(tasks[0])
    assert not await store.claim(tasks[0])
    await store.reconcile()
    monkeypatch.setattr(service, "send", AsyncMock(side_effect=asyncio.TimeoutError()))
    await s.pub.deliver()
    assert all(j.status == "uncertain" for j in await jobs(s))
    assert not await store.due_tasks(s.time[0] + 600)
    token = (await commands.manage("确认已发 1")).split()[-1]
    await commands.manage("确认 " + token)
    assert [j.status for j in await jobs(s)] == ["sent", "uncertain"]


@pytest.mark.asyncio
async def test_failed_assets_offline_and_reauth(scenario, monkeypatch):
    s = scenario
    await activate(s)
    s.pub.channel.read.return_value = ([post(2)], False)
    await s.pub.sync()
    with monkeypatch.context() as m:
        m.setattr(service, "get_bots", lambda: {})
        await s.pub.deliver()
        assert not s.calls
    monkeypatch.setattr(service, "material", AsyncMock(side_effect=ValueError("bad asset")))
    for delta in [0, 60, 120]:
        s.time[0] += delta
        await s.pub.deliver()
    assert not s.calls
    assert all(j.status == "failed" for j in await jobs(s))
    s.pub.channel.read.side_effect = api.AuthorizationError("授权失效")
    s.time[0] += 900
    await s.pub.tick()
    assert not (await store.state()).verified
    assert not (await store.state()).active
    assert len(s.calls) == 1
    assert len(await jobs(s)) == 2


@pytest.mark.asyncio
async def test_real_private_command(scenario):
    from nonebot.message import handle_event
    from nonebot.adapters.onebot.v11 import PrivateMessageEvent

    s = scenario
    for uid in (201, 200):
        event = PrivateMessageEvent(
            time=DAY,
            self_id=100,
            post_type="message",
            sub_type="friend",
            message_type="private",
            user_id=uid,
            sender={"user_id": uid},
            message_id=uid,
            message="/动态管理",
            original_message="/动态管理",
            raw_message="/动态管理",
            font=0,
        )
        await handle_event(s.bot, event)
    assert len(s.calls) == 1
    assert s.calls[0][1]["user_id"] == 200
    assert "动态播报已暂停" in str(s.calls[0][1]["message"])


@pytest.mark.asyncio
async def test_partial_fetch_restart_remove_group(scenario, monkeypatch):
    s = scenario
    await activate(s)
    before = (await store.state()).synced
    s.pub.channel.read.side_effect = api.ChannelError("分页游标异常")
    s.time[0] += 900
    await s.pub.tick()
    assert (await store.state()).synced == before
    assert not await jobs(s)
    s.pub.channel.read.side_effect = None
    s.pub.channel.read.return_value = ([post(2)], False)
    await s.pub.sync()
    monkeypatch.setattr(config, "ricc_groups", ["500"])
    other = service.Publisher()
    other.channel.read = s.pub.channel.read
    await other.tick()
    assert [j.status for j in await jobs(s)] == ["sent", "skipped"]
    assert s.calls[0][1]["group_id"] == 500
    assert len(s.calls) == 1


@pytest.mark.asyncio
async def test_identity_change_requires_operator(scenario, monkeypatch):
    s = scenario
    await activate(s)
    monkeypatch.setattr(service, "lookup_source", AsyncMock(return_value=api.Source("new", "400", "changed")))
    s.time[0] += 900
    await s.pub.tick()
    assert not (await store.state()).verified
    assert not (await store.state()).active
    assert s.calls[-1][1]["user_id"] == 200
    await commands.manage("验证")
    assert not (await store.state()).tested
    assert "未开启" in await commands.manage("开启")


@pytest.mark.asyncio
async def test_read_denied_then_refresh_only_once():
    channel = api.Channel()
    channel._read_ok = True
    channel.identity = SOURCE.identity
    channel._bearer = "old"
    channel._login = AsyncMock()
    channel._pages = AsyncMock(side_effect=api.AuthorizationError("denied"))
    with pytest.raises(api.AuthorizationError, match="denied"):
        await channel.read(SOURCE)
    assert channel._login.await_count == 1
    assert channel._pages.await_count == 2


def test_music_and_multiple_pictures():
    music = normalize({**RAW, "type": "music", "coverUrl": "cover", "assets": [{"type": "music", "url": "track"}]}, {})
    assert music.images() == ["image", "cover"]
    assert "track" not in music.images()
    pics = normalize({**RAW, "type": "pic", "assets": [{"type": "image", "url": str(i)} for i in range(3)]}, {})
    html = render.build_html(pics, {k: k for k in pics.images()})
    assert html.count("<img ") == 4
    assert "gallery multi" in html
