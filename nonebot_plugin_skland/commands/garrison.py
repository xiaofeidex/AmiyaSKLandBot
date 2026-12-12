"""卫戍协议战绩命令"""

import time
from datetime import datetime

from nonebot import logger
from nonebot_plugin_orm import async_scoped_session
from nonebot_plugin_user import UserSession, get_user
from nonebot_plugin_alconna import At, Match, Arparma, UniMessage

from ..model import SkUser
from ..api import SklandAPI
from ..exception import SklandException
from .selection import check_user_character
from ..schemas import CRED
from ..services.auth import refresh_credentials
from ..config import config
from ..render import render_garrison, render_garrison_all, render_garrison_new
from ..garrison import (
    DEBUG,
    build_all_view,
    build_latest_view,
    build_view,
    render_all_text,
    render_latest_text,
    render_text,
)
from ..utils.message import send_reaction, send_request_error


# 玩家头像 CDN（status.avatar 有时只给 id，需要自己拼）
AVATAR_CDN = "https://web.hycdn.cn/arknights/game/assets/avatar/"

# 主题信息（logo / 赛季名）缓存，避免每次都请求公开资源接口
_THEME_CACHE: dict[str, tuple[float, dict]] = {}
_THEME_TTL = 3600.0


async def _logo_data_uri(url: str) -> str:
    """下载 logo，裁掉四周透明留白，转成 data URI（避免远端图带空白，也少一次渲染请求）。"""
    import base64
    import io

    import httpx
    from PIL import Image

    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(url)
        resp.raise_for_status()

    image = Image.open(io.BytesIO(resp.content)).convert("RGBA")
    bbox = image.getbbox()  # 非透明区域
    if bbox:
        image = image.crop(bbox)

    # 上色：保留原图 alpha，颜色换成「近白 → 青」的横向渐变，匹配暗色主题
    tinted = Image.new("RGBA", image.size)
    width, height = image.size
    start, end = (234, 245, 241), (47, 208, 172)
    for x in range(width):
        ratio = x / max(1, width - 1)
        color = tuple(int(start[i] + (end[i] - start[i]) * ratio) for i in range(3))
        for y in range(height):
            tinted.putpixel((x, y), (*color, 255))
    tinted.putalpha(image.getchannel("A"))

    buffer = io.BytesIO()
    tinted.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


async def _get_theme() -> dict:
    """返回 {"logo": ..., "season": ...}；失败时返回空字典，不影响出图。"""
    now = time.time()
    cached = _THEME_CACHE.get("theme")
    if cached and now - cached[0] < _THEME_TTL:
        return cached[1]
    try:
        data = await SklandAPI.garrison_resource()
    except Exception as error:  # noqa: BLE001
        logger.warning(f"[skland] 卫戍战绩：获取主题资源失败，使用文字标题：{error}")
        return {}

    images = data.get("image") or []
    seasons = data.get("seasons") or []
    logo_url = (images[0].get("logoPc") or images[0].get("logoMobile") or "") if images else ""

    logo = ""
    if logo_url:
        try:
            logo = await _logo_data_uri(logo_url)
        except Exception as error:  # noqa: BLE001
            logger.warning(f"[skland] 卫戍战绩：logo 处理失败，改用原地址：{error}")
            logo = logo_url

    theme = {
        "logo": logo,
        "banner": (images[0].get("backgroundPc") or "") if images else "",
        "season": (seasons[0].get("name") or "") if seasons else "",
        "chars": {c["charId"]: c for c in (data.get("chars") or []) if c.get("charId")},
        "items": {i["itemId"]: i for i in (data.get("items") or []) if i.get("itemId")},
        "bonds": {b["bondId"]: b for b in (data.get("bonds") or []) if b.get("bondId")},
        "strategies": {s["strategyId"]: s for s in (data.get("strategies") or []) if s.get("strategyId")},
    }
    _THEME_CACHE["theme"] = (now, theme)
    return theme


@refresh_credentials
async def _get_player_status(user: SkUser, uid: str) -> dict:
    return await SklandAPI.ark_player_status(
        CRED(cred=user.cred, token=user.cred_token, userId=user.skland_user_id),
        uid,
    )


@refresh_credentials
async def _get_garrison_records(user: SkUser, uid: str):
    return await SklandAPI.get_garrison_history(
        CRED(cred=user.cred, token=user.cred_token, userId=user.skland_user_id),
        uid,
    )


async def garrison_handler(
    user_session: UserSession,
    session: async_scoped_session,
    result: Arparma,
    target: Match[At | int],
    *,
    role_index: int | None = None,
):
    """查询卫戍协议战绩。

    当前输出文字版；图片卡（str garrison.html.jinja2）留待模板就绪后接入。
    """
    match_index: int | None = None
    if target.available:
        if isinstance(target.result, At):
            target_id = (await get_user(user_session.platform, str(target.result.target))).id
        else:
            # 纯数字 = 场次序号（1 = 最新）
            match_index = int(target.result)
            target_id = user_session.user_id
    else:
        target_id = user_session.user_id

    selected = await check_user_character(
        target_id, user_session, session, app_code="arknights", role_index=role_index
    )
    if selected is None:
        return
    user, character = selected
    if not user.skland_user_id:
        await session.rollback()
        await UniMessage("账号身份尚未同步,请先执行 sk char update").send(at_sender=True)
        return

    send_reaction(user_session, "processing")
    try:
        records = await _get_garrison_records(user, str(character.uid))
    except SklandException as error:
        await session.commit()
        await send_request_error(error)
        return

    # 玩家信息（头像/等级/UID）来自 /game/player/info；取失败就退化，不影响战绩
    # 注意：必须在 commit 之前读 user 的属性，commit 会让 ORM 属性过期，
    # 之后再访问就会抛 MissingGreenlet。
    avatar = uid_text = joined = ""
    level = None
    name = ""
    server = ""
    try:
        status = await _get_player_status(user, str(character.uid))
        avatar_info = status.get("avatar") or {}
        avatar = str(avatar_info.get("url") or "")
        if not avatar and avatar_info.get("id"):
            # 部分版本只返回 {type, id}，按官方 CDN 规律拼出来
            avatar = f"{AVATAR_CDN}{avatar_info['id']}.png"
        uid_text = str(status.get("uid") or "")
        name = str(status.get("name") or "")
        level = status.get("level") or None
        register_ts = status.get("registerTs") or 0
        if register_ts:
            joined = datetime.fromtimestamp(register_ts).strftime("%Y-%m-%d")
        if not avatar:
            logger.warning("[skland] 卫戍战绩：玩家信息里没有 avatar.url")
    except Exception as error:  # noqa: BLE001
        logger.warning(f"[skland] 卫戍战绩：获取玩家信息失败，忽略头像：{type(error).__name__}: {error}")

    # ORM 字段是 nickname / server_name（全小写），不是 nickName
    if not name:
        name = str(getattr(character, "nickname", "") or "")
    server = str(getattr(character, "server_name", "") or "")

    await session.commit()

    theme = await _get_theme()

    # /卫戍战绩 new（最新一场）或 /卫戍战绩 <序号>（第 N 场）
    if result.find("garrison.new") or match_index is not None:
        if not records:
            await UniMessage("还没有查到对局记录。").send()
            send_reaction(user_session, "done")
            return

        ordered = sorted(records, key=lambda item: int(item.get("gameEndTs") or 0), reverse=True)
        position = match_index or 1
        if position < 1 or position > len(ordered):
            await UniMessage(f"只有 {len(ordered)} 场记录，序号需要在 1 ~ {len(ordered)} 之间。").send()
            send_reaction(user_session, "done")
            return

        latest = ordered[position - 1]
        latest_view = build_latest_view(
            latest,
            index=position,
            total=len(ordered),
            records=records,
            name=name,
            level=level,
            brand=config.brand_name,
            avatar=avatar,
            uid=uid_text,
            joined=joined,
            season=theme.get("season", ""),
            logo=theme.get("logo", ""),
            banner=theme.get("banner", ""),
            server=server,
            chars=theme.get("chars"),
            items=theme.get("items"),
            bonds=theme.get("bonds"),
            strategies=theme.get("strategies"),
        )
        chart = latest_view["chart"]
        props = dict(latest_view)
        props.update(
            {
                "chart_points": chart["points"],
                "chart_area": chart["area"],
                "chart_last_x": chart["last_x"],
                "chart_last_y": chart["last_y"],
                "chart_count": chart["count"],
                "chart_delta": chart["delta"],
            }
        )
        if DEBUG["unknown_boss"] or DEBUG["equip_ids"]:
            logger.warning(
                "[skland] 卫戍战绩：未识别的数据 "
                f"bossId={DEBUG['unknown_boss']} equips={DEBUG['equip_ids']}"
            )

        try:
            image = await render_garrison_new(props)
        except Exception as error:  # noqa: BLE001
            logger.exception(f"[skland] 卫戍最新战绩卡渲染失败：{error}")
            await UniMessage(render_latest_text(latest_view)).send()
        else:
            await UniMessage.image(raw=image).send()
        send_reaction(user_session, "done")
        return

    # /卫戍协议 all：近 N 场网格总览
    if result.find("garrison.all"):
        limit = result.query("garrison.limit.count") or 20
        try:
            limit = max(1, min(40, int(limit)))
        except (TypeError, ValueError):
            limit = 20

        all_view = build_all_view(
            records,
            name=name,
            level=level,
            brand=config.brand_name,
            avatar=avatar,
            uid=uid_text,
            joined=joined,
            season=theme.get("season", ""),
            logo=theme.get("logo", ""),
            banner=theme.get("banner", ""),
            server=server,
            limit=limit,
        )
        try:
            image = await render_garrison_all(all_view)
        except Exception as error:  # noqa: BLE001
            logger.exception(f"[skland] 卫戍总览卡渲染失败：{error}")
            await UniMessage(render_all_text(all_view)).send()
        else:
            await UniMessage.image(raw=image).send()
        send_reaction(user_session, "done")
        return

    view = build_view(
        records,
        name=name,
        level=level,
        brand=config.brand_name,
        avatar=avatar,
        uid=uid_text,
        joined=joined,
        season=theme.get("season", ""),
        logo=theme.get("logo", ""),
        banner=theme.get("banner", ""),
        server=server,
    )
    props = dict(view)
    props["level_text"] = f"Lv.{view['level']}" if view.get("level") else ""
    props["top_bands"] = view["top_bands"]
    props["empty_text"] = "" if view["records"] else "没有查到对局记录。"
    props["records"] = view["records"][:5]

    try:
        image = await render_garrison(props)
    except Exception as error:  # noqa: BLE001
        logger.exception(f"[skland] 卫戍战绩卡渲染失败：{error}")
        await UniMessage(render_text(view)).send()
    else:
        await UniMessage.image(raw=image).send()
    send_reaction(user_session, "done")
