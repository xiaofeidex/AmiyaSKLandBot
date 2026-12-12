"""把 ArkCard 转成新版「DOCTOR PROFILE」卡片所需的视图数据。

设计原则：Python 端把所有字段算成**成品字符串/URL**，模板只做排版，
避免模板里出现大量判断导致渲染失败。
"""

from __future__ import annotations

from datetime import datetime

from .filters import charId_to_avatarUrl, format_timestamp

# 基建房间顺序（跟游戏内 + 截图一致）
_ROOM_ORDER = ("control", "manufacture", "trading", "power", "meeting", "hire", "training", "dormitory")


def _days_left(end_ts: int, now: float | None = None) -> int:
    now = now or datetime.now().timestamp()
    return max(0, (int(end_ts) - int(now)) // 86400)


def _fmt_last_online(ts: int, now: float | None = None) -> str:
    if not ts:
        return "未知"
    now = now or datetime.now().timestamp()
    delta = int(now) - int(ts)
    if delta < 60:
        return "刚刚"
    if delta < 3600:
        return f"{delta // 60} 分钟前"
    if delta < 86400:
        return f"{delta // 3600} 小时前"
    if delta < 86400 * 7:
        return f"{delta // 86400} 天前"
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


def _server_name(channel_master_id: str | None) -> str:
    return {"1": "官服", "2": "B服"}.get(str(channel_master_id or ""), "官服")


def _split_name(name: str, uid: str) -> tuple[str, str]:
    """截图里是 `Deseer#4361` 的形式；没有 # 就用 UID 末四位凑一个。"""
    if "#" in name:
        base, _, tag = name.partition("#")
        return base, tag
    return name, (uid[-4:] if len(uid) >= 4 else uid)


def _assist_view(card, char_info_map) -> list[dict]:
    views: list[dict] = []
    for char in card.assistChars or []:
        info = char_info_map.get(char.charId)
        name = info.name if info else char.charId
        skill_text = f"技能 Lv.{char.mainSkillLvl}"
        if char.specializeLevel > 0:
            skill_text += f" · 专精 {char.specializeLevel}"
        equip_text = ""
        if char.equip:
            equip_text = f"模组 Lv.{char.equip.level}"
        views.append(
            {
                "name": name,
                "portrait": char.portrait,
                "level": char.level,
                "potential": char.potentialRank + 1,
                "elite": char.evolve,
                "skill_icon": char.skill,
                "skill_text": skill_text,
                "equip_icon": char.uniequip or "",
                "equip_text": equip_text,
            }
        )
    return views


def _room_chars(chars, char_info_map) -> list[dict]:
    out: list[dict] = []
    for char in chars or []:
        info = char_info_map.get(char.charId)
        out.append(
            {
                "avatar": charId_to_avatarUrl(char.charId),
                "name": info.name if info else char.charId,
            }
        )
    return out


def _room(name: str, level: int, note: str, chars, char_info_map) -> dict:
    return {
        "name": name,
        "level": level,
        "note": note,
        "chars": _room_chars(chars, char_info_map),
    }


def _base_rooms(card) -> list[dict]:
    building = card.building
    char_info_map = card.charInfoMap
    rooms: list[dict] = []

    # 控制中枢
    if building.control:
        rooms.append(_room("控制中枢", building.control.level, "", building.control.chars, char_info_map))

    # 制造站
    for manu in building.manufactures or []:
        cap = manu.capacity // manu.weight if manu.weight else manu.capacity
        note = f"库存 {manu.complete}/{cap}" if cap else ""
        rooms.append(_room("制造站", manu.level, note, manu.chars, char_info_map))

    # 贸易站
    for trading in building.tradings or []:
        note = f"订单 {len(trading.stock)}/{trading.stockLimit}" if trading.stockLimit else ""
        rooms.append(_room("贸易站", trading.level, note, trading.chars, char_info_map))

    # 发电站
    for power in building.powers or []:
        rooms.append(_room("发电站", power.level, "", power.chars, char_info_map))

    # 会客室
    if building.meeting:
        clue = building.meeting.clue
        note = "线索交流中" if clue.sharing else f"线索 {len(clue.board)}/7"
        rooms.append(_room("会客室", building.meeting.level, note, building.meeting.chars, char_info_map))

    # 办公室
    if building.hire:
        note = f"刷新 {building.hire.refreshCount}/3"
        rooms.append(_room("办公室", building.hire.level, note, building.hire.chars, char_info_map))

    # 训练室
    if building.training:
        training = building.training
        note = ""
        if training.trainee and training.trainee.charId in char_info_map:
            note = f"训练中 · {char_info_map[training.trainee.charId].name}"
        chars = []
        if training.trainee:
            chars.append(training.trainee)
        if training.trainer:
            chars.append(training.trainer)
        room = _room("训练室", training.level, note, [], char_info_map)
        for c in chars:
            info = char_info_map.get(c.charId)
            room["chars"].append(
                {
                    "avatar": charId_to_avatarUrl(c.charId),
                    "name": info.name if info else c.charId,
                }
            )
        rooms.append(room)

    # 宿舍
    for dorm in building.dormitories or []:
        rooms.append(_room("宿舍", dorm.level, f"舒适度 {dorm.comfort}", dorm.chars, char_info_map))

    return rooms


def build_profile(
    card,
    *,
    channel_master_id: str | None = None,
    brand: str = "Amiya Bot",
    version: str = "v0.8.0",
    rogue_rows: list[dict] | None = None,
    room_limit: int = 16,
) -> dict:
    """生成模板所需的完整视图数据。"""
    status = card.status
    now = datetime.now().timestamp()
    name, tag = _split_name(status.name, status.uid)

    # ---- 顶部数字条 ----
    stats = [
        {"label": "持有干员", "value": status.charCnt, "unit": ""},
        {"label": "时装", "value": status.skinCnt, "unit": ""},
        {"label": "蚀刻章", "value": card.medal.total, "unit": ""},
        {"label": "月卡剩余", "value": _days_left(status.subscriptionEnd, now), "unit": "天"},
        {"label": "最后上线", "value": _fmt_last_online(status.lastOnlineTs, now), "unit": "", "compact": True},
    ]

    # ---- 实时数据 ----
    ap_left = status.ap.completeRecoveryTime - now
    live = [
        {
            "label": "理智",
            "value": status.ap.ap_now,
            "max": status.ap.max,
            "sub": f"回满 {format_timestamp(ap_left)}" if ap_left > 0 else "已回满",
        },
        {
            "label": "每日任务",
            "value": card.routine.daily.current,
            "max": card.routine.daily.total,
            "sub": "日常",
            "warn": card.routine.daily.current < card.routine.daily.total,
        },
        {
            "label": "每周任务",
            "value": card.routine.weekly.current,
            "max": card.routine.weekly.total,
            "sub": "周常",
            "warn": card.routine.weekly.current < card.routine.weekly.total,
        },
        {
            "label": "剿灭合成玉",
            "value": card.campaign.reward.current,
            "max": card.campaign.reward.total,
            "sub": "本周",
        },
        {
            "label": "保全派驻",
            "value": card.tower.reward.higherItem.current,
            "max": card.tower.reward.higherItem.total,
            "sub": f"数据增补条 {card.tower.reward.lowerItem.current}/{card.tower.reward.lowerItem.total}",
        },
        {
            "label": "无人机",
            "value": card.building.labor.labor_now,
            "max": card.building.labor.maxValue,
            "sub": "基建",
        },
        {
            "label": "公开招募",
            "value": len(card.recruit),
            "max": None,
            "sub": f"{card.recruit_finished} 已完成 · {len(card.recruit) - card.recruit_finished} 进行中",
        },
        {
            "label": "线索",
            "value": len(card.building.meeting.clue.board) if card.building.meeting else 0,
            "max": 7,
            "sub": "会客室",
        },
    ]

    rooms = _base_rooms(card)[:room_limit]

    return {
        "brand": brand,
        "version": version,
        "fetched_at": datetime.now().strftime("%m-%d %H:%M"),
        "doctor": {
            "name": name,
            "tag": tag,
            "uid": status.uid,
            "server": _server_name(channel_master_id),
            "level": status.level,
            "register": status.register_time,
            "avatar": status.avatar.url,
        },
        "stats": stats,
        "live": live,
        "assists": _assist_view(card, card.charInfoMap),
        "rogue": rogue_rows or [],
        "rooms": rooms,
        "footer": {
            "left": f"森空岛 · 实时拉取 {datetime.now().strftime('%Y-%m-%d %H:%M')} · 数据以游戏内为准",
        },
    }


def fallback_text(card) -> str:
    """渲染失败时的文字兜底，保证用户至少能拿到关键数据。"""
    status = card.status
    ap = status.ap
    return (
        f"Dr. {status.name}（Lv.{status.level}｜UID {status.uid}）\n"
        f"持有干员 {status.charCnt} · 时装 {status.skinCnt} · 蚀刻章 {card.medal.total}\n"
        f"理智 {ap.ap_now}/{ap.max} · 每日 {card.routine.daily.current}/{card.routine.daily.total}"
        f" · 每周 {card.routine.weekly.current}/{card.routine.weekly.total}\n"
        f"剿灭 {card.campaign.reward.current}/{card.campaign.reward.total}"
        f" · 无人机 {card.building.labor.labor_now}/{card.building.labor.max_value if hasattr(card.building.labor, 'max_value') else card.building.labor.maxValue}\n\n"
        "（卡片渲染超时，先给你文字版，稍后重试可以拿到图片）"
    )