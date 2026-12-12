"""`/方舟数据`：新版浅色「DOCTOR PROFILE」档案卡。

和 `/skland` 的区别：
- `/skland`  —— 原版深色卡，带着背景图与暗语（背景/线索），一直是主入口
- `/方舟数据` —— 信息密度更高的档案卡：实时数据 8 格 + 集成战略 + 基建全房间
"""

from nonebot import logger
from nonebot_plugin_orm import async_scoped_session
from nonebot_plugin_user import UserSession, get_user
from nonebot_plugin_alconna import At, Match, UniMessage

from ..config import config
from ..version import VERSION
from ..ark_profile import build_profile, fallback_text
from ..player_data import get_ark_card
from ..exception import SklandException
from .selection import check_user_character
from ..render import render_ark_profile
from ..services.rogue_summary import get_rogue_rows
from ..utils.message import send_reaction, send_request_error


async def ark_data_handler(
    session: async_scoped_session,
    user_session: UserSession,
    target: Match[At | int],
    *,
    role_index: int | None = None,
):
    """博士档案卡查询"""

    if target.available:
        target_platform_id = target.result.target if isinstance(target.result, At) else target.result
        target_id = (await get_user(user_session.platform, str(target_platform_id))).id
    else:
        target_id = user_session.user_id

    selected = await check_user_character(
        target_id, user_session, session, app_code="arknights", role_index=role_index
    )
    if selected is None:
        return
    user, ark_character = selected
    send_reaction(user_session, "processing")

    try:
        info = await get_ark_card(user, ark_character)
    except SklandException as error:
        await session.commit()
        await send_request_error(error)
        return

    # ⚠️ 必须在 commit 之前把要用的字段取出来：
    # commit 会让 ORM 属性过期，之后再访问会触发懒加载，
    # 而懒加载必须在 greenlet 上下文里（即 await 处），否则抛 MissingGreenlet。
    uid = str(ark_character.uid)
    channel_master_id = ark_character.channel_master_id
    cred_value = user.cred
    cred_token = user.cred_token
    skland_user_id = user.skland_user_id

    await session.commit()
    if not info:
        return

    # 集成战略要额外 6 次请求，失败只是少一张表
    try:
        rogue_rows = await get_rogue_rows(cred_value, cred_token, skland_user_id, uid)
    except Exception as error:  # noqa: BLE001
        logger.warning(f"[skland] 集成战略汇总拉取失败，档案卡省略该区块：{error}")
        rogue_rows = []

    try:
        props = build_profile(
            info,
            channel_master_id=channel_master_id,
            brand=config.brand_name,
            version=f"v{VERSION}",
            rogue_rows=rogue_rows,
        )
        image = await render_ark_profile(props)
    except Exception as error:  # noqa: BLE001
        logger.exception(f"[skland] 档案卡渲染失败，改用文字：{error}")
        send_reaction(user_session, "done")
        await UniMessage.text(fallback_text(info)).send(reply_to=True)
        return

    send_reaction(user_session, "done")
    await UniMessage.image(raw=image).send(reply_to=True)
