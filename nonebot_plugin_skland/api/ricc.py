"""Read-only channel client for the one server-selected, already bound role."""

import time
import hashlib
from dataclasses import field, dataclass

import httpx
from sqlalchemy import select
from nonebot_plugin_orm import get_session

from .login import SklandLoginAPI
from ..model import SkUser, Character
from ..ricc.content import Post, normalize

ORIGIN = "https://ak-webview.hypergryph.com"
API = f"{ORIGIN}/sub-server/communication-channel/api/"


class ChannelError(Exception):
    """Only fixed, non-sensitive diagnostics may cross this boundary."""


class AuthorizationError(ChannelError):
    pass


@dataclass(frozen=True)
class Source:
    identity: str
    uid: str = field(repr=False)
    account_token: str = field(repr=False)


async def lookup_source(uid: str) -> Source:
    if not uid or not uid.isdecimal():
        raise AuthorizationError("服务器未正确配置采集 UID")
    async with get_session() as session:
        rows = (
            await session.execute(
                select(SkUser.owner_id, SkUser.skland_user_id, Character.channel_master_id, SkUser.access_token)
                .join(Character, Character.account_id == SkUser.id)
                .where(Character.app_code == "arknights", Character.uid == uid, Character.role_id == uid)
                .limit(2)
            )
        ).all()
    if len(rows) != 1:
        raise AuthorizationError("指定 UID 未绑定或有多条匹配，请在服务器检查")
    owner, account, server, token = rows[0]
    if not account or not token:
        raise AuthorizationError("指定绑定缺少账号身份或授权，请由账号本人更新绑定")
    identity = hashlib.sha256(f"{owner}/{account}/{server}/{uid}".encode()).hexdigest()
    return Source(identity, uid, token)


class Channel:
    def __init__(self) -> None:
        self.clear()

    def clear(self) -> None:
        self.identity = ""
        self._bearer = ""
        self._expires = 0.0
        self._read_ok = False

    async def _request(self, client: httpx.AsyncClient, endpoint: str, **kwargs) -> dict:
        auth = endpoint == "auth/token"
        headers = {"Origin": ORIGIN, "Referer": ORIGIN + "/page/communication-channel"}
        if not auth:
            headers["Authorization"] = f"Bearer {self._bearer}"
        resp = await client.request(
            "POST" if auth else "GET", endpoint, headers=headers, follow_redirects=False, **kwargs
        )
        if resp.status_code in (401, 403):
            raise AuthorizationError("频道拒绝了当前授权")
        if resp.status_code != 200:
            raise ChannelError(f"频道 {endpoint} 返回 HTTP {resp.status_code}")
        payload = resp.json()
        if not isinstance(payload, dict):
            raise ChannelError("频道响应格式异常")
        if payload.get("code") != 0:
            if auth or str(payload.get("code")) in {"401", "403"}:
                raise AuthorizationError("频道授权未通过，请检查角色授权兼容性")
            raise ChannelError(f"频道 {endpoint} 返回业务错误")
        if not isinstance(payload.get("data"), dict):
            raise ChannelError("频道数据缺失")
        return payload["data"]

    async def _login(self, client: httpx.AsyncClient, source: Source) -> None:
        self.clear()
        try:
            grant = await SklandLoginAPI.get_grant_code(source.account_token, 1)
            role = await SklandLoginAPI.get_role_token_by_uid(source.uid, grant)
        except httpx.HTTPError:
            raise ChannelError("账号服务网络异常") from None
        except Exception:
            raise AuthorizationError("无法取得指定角色授权，请检查现有绑定") from None
        data = await self._request(client, "auth/token", json={"token": role})
        bearer = data.get("accessToken")
        if not isinstance(bearer, str) or not bearer or not bearer.isascii() or not bearer.isprintable():
            raise AuthorizationError("未取得可用的频道会话")
        if data.get("uid") is not None and str(data["uid"]) != source.uid:
            raise AuthorizationError("频道身份与配置的 UID 不一致，已停止")
        ttl = int(data.get("expiresIn") or 0)
        self._expires = time.monotonic() + ttl if ttl > 0 else 0
        self._bearer = bearer
        self.identity = source.identity

    async def _pages(self, client: httpx.AsyncClient) -> list[Post]:
        emojis = (await self._request(client, "emojis")).get("emojis")
        if not isinstance(emojis, dict):
            raise ChannelError("表情清单格式异常")
        params = {"category": "all", "limit": "20"}
        seen: set[str] = set()
        posts: dict[str, Post] = {}
        for _ in range(50):
            data = await self._request(client, "posts", params=params)
            if not isinstance(data.get("posts"), list) or not isinstance(data.get("hasMore"), bool):
                raise ChannelError("频道分页格式异常")
            for raw in data["posts"]:
                post = normalize(raw, emojis)
                posts.setdefault(post.id, post)
            if not data["hasMore"]:
                if not posts:
                    raise ChannelError("频道列表为空，保留上次快照")
                return list(posts.values())
            cursor = data.get("nextCursor")
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                raise ChannelError("频道分页游标异常")
            params["cursor"] = cursor
            seen.add(cursor)
        raise ChannelError("超过分页上限，未使用不完整数据")

    async def read(self, source: Source) -> tuple[list[Post], bool]:
        if source.identity != self.identity:
            self.clear()
        expired = bool(self._expires and time.monotonic() >= self._expires)
        renewed = expired and self._read_ok
        async with httpx.AsyncClient(base_url=API, timeout=15) as client:
            if not self._bearer or expired:
                await self._login(client, source)
            try:
                posts = await self._pages(client)
            except AuthorizationError:
                if not self._read_ok:
                    raise
                # At most one reauthorization, never switch accounts.
                await self._login(client, source)
                posts = await self._pages(client)
                renewed = True
        self._read_ok = True
        return posts, renewed
