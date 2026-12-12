"""卫戍协议（STRONGHOLD PROTOCOL）战绩：视图构建与文字渲染。

数据来源（2026-11 实测）：
    GET /api/v1/game/garrison/guide/history-log?uid=<游戏uid>&targetUserId=<森空岛uid>
      需要 cred + sign，返回 data.records[]（每场对局一条）
    GET /api/v1/game/garrison/guide/resource
      公开接口，提供盟约/羁绊/赛季名称（已固化到下面的表里，避免每次请求）

records[] 关键字段：
    completeState  1=模拟成功 0=模拟中断
    passRound      打到第几回合
    modeType       SINGLE / MULTI
    modeDifficulty NORMAL / HARD / ABYSS / FUNNY
    bandId         所用盟约，见 BAND_NAMES
    killCnt        击杀数
    trophyBefore/After 奖杯变化
    chessSquad[]   出战棋子（chessInfo.charName / chessLevel / chessId 以 _b 结尾为金色）
    bondInfo[]     激活的羁绊层数
    gameStartTs / gameEndTs  秒级时间戳
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

SEASON_NAME = "规程"

# 干员头像（森空岛 CDN，与插件 filters.py 用的同一套）
CHAR_AVATAR = "https://web.hycdn.cn/arknights/game/assets/char/avatar/{char_id}.png"
# 盟约图标：guide/resource 的 strategies[].iconUrl 全部符合这个规律（61/61 已核对）
BAND_ICON = "https://web.hycdn.cn/arknights/game/assets/auto_chess/band_icon/{band_id}.png"
# 羁绊图标：bonds[].iconUrl 同样符合规律（26/26 已核对）
BOND_ICON = "https://web.hycdn.cn/arknights/game/assets/auto_chess/bond_icon/{bond_id}.png"
# 没有 charId 时用 1x1 透明图，避免出现裂图
_EMPTY_AVATAR = (
    "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
)

# 难度 / 模式文案。
# 依据：攻略前端 schema 中 difficulty 枚举只有 FUNNY/NORMAL/HARD/ABYSS 四档，
# 而界面「请选择模拟难度」有五项——「入门协议」是 TUTORIAL 模式，不算难度档。
DIFFICULTY_NAMES = {
    "FUNNY": "标准模拟",
    "NORMAL": "险境模拟",
    "HARD": "绝境模拟",
    "ABYSS": "终极模拟",
}

# 棋子星级：罗马数字 + 等级样式（1 灰 2 白 3 绿 4 蓝 5 金 6 橙）
LEVEL_ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI"}

MODE_NAMES = {
    "SINGLE": "单人",
    "SOLO": "单人",
    "MULTI": "多人",
    "LOCAL": "本地",
    # 「入门协议」是独立模式，不在难度枚举里
    "TUTORIAL": "入门协议",
}

# 盟约（strategyId → 名称），来自 guide/resource
BAND_NAMES = {
    "band_amiya": "众志合一", "band_sarkazb": "坚不可摧", "band_emperor": "加急调派", "band_qalaisa": "食腐之蝶",
    "band_ioleta": "统御号令", "band_survive": "意志鼓舞", "band_price": "内部货源", "band_transfer": "纸片替身",
    "band_dance": "溃心领域", "band_copy": "幻画为真", "band_jenga": "条文修正", "band_evolve": "全场聚焦",
    "band_jesica": "集结指示", "band_takecare": "重点监护", "band_shield": "药枚实验", "band_smith": "全力熔铸",
    "band_weakness": "以己之长", "band_lmlee": "得闲饮茶", "band_fang": "协力共进", "band_amedic": "外勤医疗",
    "band_mech": "暴躁铁皮", "band_treasure": "宝藏探机", "band_upgrade": "至纯凝结", "band_breakaway": "消解空间",
    "band_damaztic": "变形同构", "band_fund": "私募基金", "band_gain": "御守之力", "band_prepfin": "强制休整",
    "band_mess": "不稳定要素", "band_protect": "献身护卫", "band_random": "好多委托！", "band_cannot": "利滚利",
    "band_ducklord": "“神秘顾客”", "band_rich": "最佳品味", "band_substitute": "替身娃娃", "band_sell": "东之极道",
    "band_support": "人才锁定", "band_high": "专享情报", "band_equipment": "精巧设计", "band_pudd": "电气化！",
    "band_closeout": "打包速递", "band_pith": "优等生", "band_limit": "正直教官", "band_bonus": "二重奏",
    "band_yan2": "黑白相易", "band_yan": "广交豪杰", "band_sargon": "沙洲梦魇", "band_pepe": "博学多通",
    "band_victoria": "自发制造", "band_harold": "人才盲盒", "band_egir": "猎人战法", "band_clementia": "崇高牺牲",
    "band_kazimier": "骑士团长", "band_mlynar": "业务指标", "band_kjerag2": "不融信念", "band_kjerag": "雪域礼赠",
    "band_siracusa": "量体裁衣", "band_bond": "团伙行动", "band_lethania": "流动乐章", "band_ursus": "无惧风雪",
    "band_iberia": "出航时刻",
}

# 羁绊（bondId → 名称）
BOND_NAMES = {
    "yanShip": "炎", "sargonShip": "萨尔贡", "victoriaShip": "维多利亚", "kjeragShip": "谢拉格",
    "egirShip": "阿戈尔", "siracusaShip": "叙拉古", "kazimierzShip": "卡西米尔", "ursusShip": "乌萨斯",
    "iberiaShip": "伊比利亚", "lethaniaShip": "莱塔尼亚", "preciShip": "精准", "swiftShip": "迅捷",
    "skillfulShip": "灵巧", "steadShip": "坚守", "deputShip": "助力", "visiShip": "远见",
    "miraShip": "奇迹", "investShip": "投资人", "raidShip": "突袭", "indomShip": "不屈",
    "maniShip": "调和", "emptyShip": "协防干员", "soloShip": "独行", "suntShip": "绝技",
    "docShip": "聚合", "arcaneShip": "奥术",
}


def _int(value, default: int = 0) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return default


def _fmt_time(ts) -> str:
    """秒级时间戳 → 本地「月-日 时:分」。"""
    value = _int(ts)
    if value <= 0:
        return ""
    try:
        return datetime.fromtimestamp(value).strftime("%m-%d %H:%M")
    except (OverflowError, OSError, ValueError):
        return ""


def _duration(start_ts, end_ts) -> str:
    seconds = _int(end_ts) - _int(start_ts)
    if seconds <= 0:
        return ""
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes}分{seconds}秒" if minutes else f"{seconds}秒"


def _record_view(record: dict) -> dict:
    squad = []
    for chess in record.get("chessSquad") or []:
        info = chess.get("chessInfo") or {}
        char_id = info.get("charId") or chess.get("charId") or ""
        golden = str(chess.get("chessId", "")).endswith("_b") or str(
            info.get("id", "")
        ).endswith("_b")
        level = _int(info.get("chessLevel"))
        squad.append(
            {
                "name": info.get("charName") or char_id or "?",
                "charId": char_id,
                "avatar": CHAR_AVATAR.format(char_id=char_id) if char_id else _EMPTY_AVATAR,
                "level": level,
                "level_roman": LEVEL_ROMAN.get(level, str(level)),
                "level_class": f"lv{min(6, max(1, level))}",
                "golden": golden,
                "golden_class": "gold" if golden else "",
                "items": len(chess.get("equips") or []),
            }
        )
    squad.sort(key=lambda c: (-c["level"], not c["golden"]))

    bonds = []
    for b in record.get("bondInfo") or []:
        layer = _int(b.get("layer"))
        if layer <= 0:  # layer=0 表示只激活没叠层，不展示
            continue
        bond_id = b.get("bondId") or ""
        bonds.append(
            {
                "name": BOND_NAMES.get(bond_id, bond_id or "?"),
                "bondId": bond_id,
                "icon": BOND_ICON.format(bond_id=bond_id) if bond_id else _EMPTY_AVATAR,
                "layer": layer,
            }
        )
    bonds.sort(key=lambda b: -b["layer"])

    band_id = record.get("bandId") or ""
    win = _int(record.get("completeState")) == 1
    return {
        "win": win,
        "result_class": "win" if win else "lose",
        "result_label": "通关" if win else "中断",
        "round": _int(record.get("passRound")),
        "kills": _int(record.get("killCnt")),
        "band": BAND_NAMES.get(band_id, band_id or "?"),
        "band_id": band_id,
        "band_icon": BAND_ICON.format(band_id=band_id) if band_id else _EMPTY_AVATAR,
        "difficulty": DIFFICULTY_NAMES.get(
            str(record.get("modeDifficulty")), str(record.get("modeDifficulty") or "")
        ),
        "mode": MODE_NAMES.get(str(record.get("modeType")), str(record.get("modeType") or "")),
        "when": _fmt_time(record.get("gameEndTs")),
        "duration": _duration(record.get("gameStartTs"), record.get("gameEndTs")),
        "seconds": max(0, _int(record.get("gameEndTs")) - _int(record.get("gameStartTs"))),
        "day": datetime.fromtimestamp(_int(record.get("gameEndTs"))).strftime("%m-%d")
        if _int(record.get("gameEndTs"))
        else "",
        "trophy": (_int(record.get("trophyBefore")), _int(record.get("trophyAfter"))),
        "squad": squad,
        "bonds": bonds,
        "ts": _int(record.get("gameEndTs")),
    }


def build_view(
    records: list,
    *,
    name: str = "",
    level: int | None = None,
    brand: str = "Amiya Bot",
    avatar: str = "",
    uid: str = "",
    joined: str = "",
    season: str = "",
    logo: str = "",
    banner: str = "",
    server: str = "",
) -> dict:
    """把 history-log 的 records 整理成视图（文字与图片共用）。"""
    items = [_record_view(r) for r in (records or [])]
    items = [i for i in items if i["ts"] > 0]
    items.sort(key=lambda i: -i["ts"])

    total = len(items)
    wins = sum(1 for i in items if i["win"])
    best_round = max((i["round"] for i in items), default=0)
    avg_round = round(sum(i["round"] for i in items) / total, 1) if total else 0
    kills = sum(i["kills"] for i in items)
    # 奖杯取最新一局结束时的值（items 已按时间倒序）；历史最高会虚高
    trophy = items[0]["trophy"][1] if items else 0

    band_counter: dict[str, dict] = {}
    for item in items:
        entry = band_counter.setdefault(
            item["band"], {"name": item["band"], "count": 0, "icon": item["band_icon"]}
        )
        entry["count"] += 1
    top_bands = sorted(band_counter.values(), key=lambda e: -e["count"])[:3]

    return {
        "name": name,
        "level": level,
        "brand": brand,
        "avatar": avatar,
        "uid": uid,
        "joined": joined,
        "logo": logo,
        "banner": banner,
        "server": server,
        # 头部信息行在 Python 里拼好，模板只负责输出
        "info_line": " ｜ ".join(
            part
            for part in (
                name,
                f"Lv.{level}" if level else "",
                server,
                f"UID {uid}" if uid else "",
                f"入职 {joined}" if joined else "",
            )
            if part
        ),
        "season": season or SEASON_NAME,
        "total": total,
        "wins": wins,
        "win_rate": round(wins / total * 100) if total else 0,
        "best_round": best_round,
        "avg_round": avg_round,
        "kills": kills,
        "trophy": trophy,
        **_trophy_flat(trophy),
        "top_bands": top_bands,
        "records": items,
    }


def render_text(view: dict, limit: int = 5) -> str:
    """文字版战绩。"""
    header = f"🛡 卫戍协议 · {view['season']}"
    if view.get("name"):
        header += f" · {view['name']}"
    lines = [header]

    if not view["total"]:
        lines.append("")
        lines.append("没有查到对局记录。")
        lines.append("（森空岛只收录通过 App/网页同步过的对局）")
        return "\n".join(lines)

    lines.append(
        f"共 {view['total']} 场 ｜ 通关 {view['wins']}（{view['win_rate']}%）"
        f" ｜ 最高 {view['best_round']} 回合 ｜ 均 {view['avg_round']} 回合"
    )
    lines.append(f"累计击杀 {view['kills']} ｜ 当前奖杯 {view['trophy']}")
    if view["top_bands"]:
        bands = "、".join(f"{b['name']}×{b['count']}" for b in view["top_bands"])
        lines.append(f"常用盟约：{bands}")

    lines.append("")
    lines.append(f"最近 {min(limit, view['total'])} 场")
    for idx, item in enumerate(view["records"][:limit], 1):
        flag = "✅" if item["win"] else "❌"
        head = (
            f"{idx}. {flag} {item['round']} 回合　{item['difficulty']}·{item['mode']}"
            f"　{item['band']}"
        )
        lines.append(head)
        detail = []
        if item["kills"]:
            detail.append(f"击杀 {item['kills']}")
        if item["when"]:
            detail.append(item["when"])
        if detail:
            lines.append("   " + " ｜ ".join(detail))
        if item["squad"]:
            names = "、".join(
                f"{c['name']}{'★' if c['golden'] else ''}{c['level']}" for c in item["squad"][:6]
            )
            more = f" 等 {len(item['squad'])} 名" if len(item["squad"]) > 6 else ""
            lines.append(f"   阵容：{names}{more}")
        if item["bonds"]:
            bonds = "、".join(f"{b['name']}{b['layer']}" for b in item["bonds"][:8])
            lines.append(f"   羁绊：{bonds}")

    return "\n".join(lines)


def _fmt_total_duration(seconds: int) -> str:
    minutes = seconds // 60
    hours, minutes = divmod(minutes, 60)
    return f"{hours} 小时 {minutes:02d} 分" if hours else f"{minutes} 分"


def build_all_view(
    records: list,
    *,
    name: str = "",
    level=None,
    brand: str = "Amiya Bot",
    avatar: str = "",
    uid: str = "",
    joined: str = "",
    season: str = "",
    logo: str = "",
    banner: str = "",
    server: str = "",
    limit: int = 20,
) -> dict:
    """近 limit 场的网格总览：每个卡片带阵容与盟约，外加赛季汇总。"""
    items = [_record_view(r) for r in (records or [])]
    items = [i for i in items if i["ts"] > 0]
    items.sort(key=lambda i: -i["ts"])

    recent = []
    for index, raw in enumerate(items[:limit], 1):
        item = dict(raw)
        item["index"] = index
        item["squad"] = item["squad"][:10]
        item["bonds"] = item["bonds"][:5]
        recent.append(item)

    total = len(items)
    wins = sum(1 for i in items if i["win"])
    best_round = max((i["round"] for i in items), default=0)
    avg_round = round(sum(i["round"] for i in items) / total, 1) if total else 0
    total_seconds = sum(i["seconds"] for i in items)

    band_stats: dict[str, dict] = {}
    bond_stats: dict[str, dict] = {}
    for item in items:
        band = band_stats.setdefault(
            item["band"], {"name": item["band"], "icon": item["band_icon"], "count": 0}
        )
        band["count"] += 1
        for bond in item["bonds"]:
            entry = bond_stats.setdefault(
                bond["name"],
                {"name": bond["name"], "icon": bond["icon"], "count": 0, "max_layer": 0},
            )
            entry["count"] += 1
            entry["max_layer"] = max(entry["max_layer"], bond["layer"])

    top_bands = sorted(band_stats.values(), key=lambda e: -e["count"])[:5]
    top_bonds = sorted(bond_stats.values(), key=lambda e: (-e["count"], -e["max_layer"]))[:5]

    return {
        "brand": brand,
        "season": season or SEASON_NAME,
        "logo": logo,
        "banner": banner,
        "avatar": avatar,
        "trophy": items[0]["trophy"][1] if items else 0,
        **_trophy_flat(items[0]["trophy"][1] if items else 0),
        "info_line": " ｜ ".join(
            part
            for part in (
                name,
                f"Lv.{level}" if level else "",
                server,
                f"UID {uid}" if uid else "",
                f"入职 {joined}" if joined else "",
            )
            if part
        ),
        "summary": {
            "total": total,
            "wins": wins,
            "win_rate": round(wins / total * 100) if total else 0,
            "best_round": best_round,
            "avg_round": avg_round,
            "plays": len(recent),
            "total_duration": _fmt_total_duration(total_seconds),
        },
        "top_bands": top_bands,
        "top_bonds": top_bonds,
        "records": recent,
        "empty_text": "" if recent else "没有查到对局记录。",
    }


def render_all_text(view: dict) -> str:
    """网格总览的文字兜底。"""
    summary = view["summary"]
    lines = [f"🛡 卫戍协议 · {view['season']} · 近 {summary['plays']} 场"]
    lines.append(
        f"总场次 {summary['total']} ｜ 通关 {summary['wins']}（{summary['win_rate']}%）"
        f" ｜ 最高 {summary['best_round']} 回合 ｜ 均 {summary['avg_round']} 回合"
    )
    lines.append(f"累计时长 {summary['total_duration']} ｜ 当前奖杯 {view['trophy']}")
    if view["top_bands"]:
        lines.append("常用策略：" + "、".join(f"{b['name']}×{b['count']}" for b in view["top_bands"]))
    if view["top_bonds"]:
        lines.append(
            "常用盟约："
            + "、".join(f"{b['name']}×{b['count']}（最高 {b['max_layer']}）" for b in view["top_bonds"])
        )

    for item in view["records"]:
        flag = "✅" if item["win"] else "❌"
        lines.append(
            f"\n#{item['index']} {flag} {item['round']} 回合　{item['difficulty']}·{item['mode']}"
            f"　{item['band']}　{item['kills']} 击杀　{item['when']}"
        )
        if item["squad"]:
            lines.append(
                "  阵容：" + "、".join(f"{c['name']}{c['level_roman']}" for c in item["squad"][:10])
            )
        if item["bonds"]:
            lines.append(
                "  盟约：" + "、".join(f"{b['name']}{b['layer']}" for b in item["bonds"])
            )
    return "\n".join(lines)


# ─────────────────────────── 最新一场（new）───────────────────────────

RES_DIR = Path(__file__).resolve().parent / "resources"
BOSS_ICON_DIR = RES_DIR / "images" / "garrison" / "boss"
TROPHY_ICON_DIR = RES_DIR / "images" / "garrison" / "trophy"

# 战绩接口返回的 bossId → 游戏 enemyId（来源：activity_table.autoChessData.bossInfoDict）
BOSS_IDS = {
    "boss_1": "enemy_9013_acstmk",
    "boss_2": "enemy_9017_achunt",
    "boss_3": "enemy_9021_acduml",
    "boss_4": "enemy_1521_dslily",
    "boss_5": "enemy_2016_csphtm",
    "boss_6": "enemy_9032_aclionk",
    "boss_7": "enemy_9033_acdeer",
    "boss_8": "enemy_9013_acstmk",
    "boss_9": "enemy_9017_achunt",
    "boss_10": "enemy_9021_acduml",
    "boss_11": "enemy_9029_acfnc",
    "boss_12": "enemy_9035_acspider",
    "boss_13": "enemy_9037_aceel",
    "boss_14": "enemy_9029_acfnc",
    "boss_15": "enemy_9035_acspider",
    "boss_16": "enemy_9037_aceel",
    "boss_17": "enemy_2124_dyjsfg",
}

# enemyId → 中文名（卫戍协议领袖）
BOSS_NAMES = {
    "enemy_9013_acstmk": "假想敌：胄",
    "enemy_9017_achunt": "假想敌：铳",
    "enemy_9021_acduml": "假想敌：管",
    "enemy_9029_acfnc": "假想敌：械",
    "enemy_9035_acspider": "假想敌：茧",
    "enemy_9037_aceel": "假想敌：鳍",
    "enemy_1521_dslily": "盐风主教昆图斯",
    "enemy_2016_csphtm": "卢西恩，“猩红血钻”",
    "enemy_9032_aclionk": "阿利斯泰尔，帝国余晖",
    "enemy_9033_acdeer": "“萨米的意志”",
    "enemy_2124_dyjsfg": "矩兽",
}

# 这些 bossId 是「隐秘核心」形态
BOSS_HIDDEN = {"boss_8", "boss_9", "boss_10", "boss_14", "boss_15", "boss_16"}

# 累计奖杯 → 等级（≥ 阈值取最高档）
TROPHY_TIERS = [(0, 1), (10, 2), (30, 3), (60, 4), (100, 5), (150, 6), (200, 7), (300, 8)]


def _file_uri(path: Path) -> str:
    try:
        return path.as_uri() if path.is_file() else ""
    except ValueError:
        return ""


def _boss_icon(boss_id: str, hidden: bool) -> str:
    """按 enemyId 找图标；找不到时按「尾部代号」模糊匹配，再不行返回空。"""
    if not boss_id:
        return ""
    base = boss_id[:-2] if boss_id.endswith("_2") else boss_id
    candidates = [f"{boss_id}_2.png", f"{boss_id}.png", f"{base}_2.png", f"{base}.png"]
    if not hidden:
        candidates.reverse()
    for name in candidates:
        uri = _file_uri(BOSS_ICON_DIR / name)
        if uri:
            return uri

    # 模糊：bossId 可能是别的写法，用后半段代号比对（如 acstmk / aclionk）
    lowered = boss_id.lower()
    for known in BOSS_NAMES:
        code = known.rsplit("_", 1)[-1]
        if len(code) >= 4 and code in lowered:
            uri = _file_uri(BOSS_ICON_DIR / f"{known}.png")
            if uri:
                return uri
    return ""


def _resolve_equip_icon(equips: list, items: dict) -> list[str]:
    """从 equips 里尽量掏出装备图标，字段名不确定所以多试几种写法。"""
    icons: list[str] = []
    for equip in equips or []:
        if not isinstance(equip, dict):
            continue
        ids = [
            equip.get("equipId"),
            equip.get("itemId"),
            equip.get("id"),
            (equip.get("equip") or {}).get("equipId") if isinstance(equip.get("equip"), dict) else None,
            (equip.get("item") or {}).get("itemId") if isinstance(equip.get("item"), dict) else None,
        ]
        for raw in ids:
            if not raw:
                continue
            key = str(raw)
            item = items.get(key) or items.get(key.rsplit("_", 1)[0])
            if item is None:
                # 前缀匹配：装备可能带强化后缀
                for item_id, value in items.items():
                    if key.startswith(item_id) or item_id.startswith(key):
                        item = value
                        break
            if item and item.get("iconUrl"):
                icons.append(item["iconUrl"])
                break
    return icons


def _trophy_state(count: int) -> dict:
    level = max(lv for threshold, lv in TROPHY_TIERS if count >= threshold)
    nxt = next(((th, lv) for th, lv in TROPHY_TIERS if th > count), None)
    return {
        "icon": _file_uri(TROPHY_ICON_DIR / f"level{level}.png"),
        "level": level,
        "next_at": nxt[0] if nxt else "",
        "next_gap": (nxt[0] - count) if nxt else "",
    }


def _trophy_flat(count: int) -> dict:
    """奖杯等级拍平成模板直接可用的字段。"""
    state = _trophy_state(count)
    return {
        "trophy_icon": state["icon"],
        "trophy_level": state["level"],
        "trophy_next_at": state["next_at"],
        "trophy_next": state["next_gap"],
    }


def _chart(records: list, width: int = 540, height: int = 104, limit: int = 20) -> dict:
    """奖杯走势折线（按时间升序，取最近 limit 场）。"""
    points_raw = sorted(
        ((_int(r.get("gameEndTs")), _int(r.get("trophyAfter"))) for r in records or []),
        key=lambda item: item[0],
    )
    values = [value for _, value in points_raw][-limit:]
    if len(values) < 2:
        return {"points": "", "area": "", "last_x": 0, "last_y": 0, "count": len(values), "delta": 0}

    pad = 6
    lo, hi = min(values), max(values)
    span = max(1, hi - lo)
    pts = []
    for index, value in enumerate(values):
        x = pad + index * (width - pad * 2) / (len(values) - 1)
        y = height - pad - (value - lo) / span * (height - pad * 2)
        pts.append((round(x, 1), round(y, 1)))

    line = " ".join(f"{x},{y}" for x, y in pts)
    area = f"{pad},{height} " + line + f" {width - pad},{height}"
    delta = values[-1] - values[0]
    return {
        "points": line,
        "area": area,
        "last_x": pts[-1][0],
        "last_y": pts[-1][1],
        "count": len(values),
        "delta": f"{'+' if delta >= 0 else ''}{delta}",
    }


# 诊断：记录未知的 bossId / 装备结构，供命令层打日志
DEBUG: dict[str, list] = {"unknown_boss": [], "equip_ids": []}


def build_latest_view(
    record: dict,
    *,
    records: list | None = None,
    name: str = "",
    level=None,
    brand: str = "Amiya Bot",
    avatar: str = "",
    uid: str = "",
    joined: str = "",
    season: str = "",
    logo: str = "",
    banner: str = "",
    server: str = "",
    chars: dict | None = None,
    items: dict | None = None,
    bonds: dict | None = None,
    strategies: dict | None = None,
    index: int = 1,
    total: int = 1,
) -> dict:
    """单场全量详情：阵容 / 装备 / 盟约 / Boss / 奖杯等级 / 走势。"""
    chars = chars or {}
    items = items or {}
    bonds_map = bonds or {}
    strategies = strategies or {}
    DEBUG["unknown_boss"].clear()
    DEBUG["equip_ids"].clear()

    win = _int(record.get("completeState")) == 1
    trophy_before = _int(record.get("trophyBefore"))
    trophy_after = _int(record.get("trophyAfter"))

    # 干员与装备
    units = []
    for chess in record.get("chessSquad") or []:
        info = chess.get("chessInfo") or {}
        char_id = str(info.get("charId") or chess.get("charId") or "")
        char = chars.get(char_id) or {}
        star = _int(info.get("chessLevel"))
        golden = str(chess.get("chessId") or "").endswith("_b") or str(info.get("id") or "").endswith("_b")

        raw_equips = chess.get("equips") or []
        icons = _resolve_equip_icon(raw_equips, items)[:2]
        if raw_equips and not icons and len(DEBUG["equip_ids"]) < 6:
            DEBUG["equip_ids"].append(str(raw_equips[0]))

        units.append(
            {
                "name": char.get("name") or info.get("charName") or char_id or "?",
                "avatar": char.get("avatarUrl") or (CHAR_AVATAR.format(char_id=char_id) if char_id else _EMPTY_AVATAR),
                "star": LEVEL_ROMAN.get(star, str(star or "")),
                "star_class": f"lv{min(6, max(1, star or 1))}",
                "elv": _int(info.get("level")) or 60,
                "gold_class": "gold" if golden else "",
                "equip_icons": icons,
            }
        )

    # 盟约叠层
    bond_rows = []
    for bond in record.get("bondInfo") or []:
        layer = _int(bond.get("layer"))
        if layer <= 0:
            continue
        bond_id = str(bond.get("bondId") or "")
        bond_rows.append(
            {
                "name": (bonds_map.get(bond_id) or {}).get("name") or BOND_NAMES.get(bond_id, bond_id),
                "icon": (bonds_map.get(bond_id) or {}).get("iconUrl") or BOND_ICON.format(bond_id=bond_id),
                "layer": layer,
            }
        )
    bond_rows.sort(key=lambda row: -row["layer"])

    # 领袖
    bosses = []
    for boss_no, boss in enumerate((record.get("acBossInfo") or [])[:4], 1):
        boss_id = str(boss.get("bossId") or boss.get("id") or "")
        enemy_id = BOSS_IDS.get(boss_id, boss_id)
        hidden = bool(boss.get("isHidden")) or boss_id in BOSS_HIDDEN
        bosses.append(
            {
                "no": boss_no,
                "icon": _boss_icon(enemy_id, hidden),
                "killed": bool(boss.get("isKilled")),
                "cls": "killed" if boss.get("isKilled") else "miss",
                "mark": "\u2713" if boss.get("isKilled") else "\u2715",
                "name": BOSS_NAMES.get(enemy_id) or BOSS_NAMES.get(enemy_id.rsplit("_", 1)[0], boss_id),
            }
        )
        if not bosses[-1]["icon"] and len(DEBUG["unknown_boss"]) < 6:
            DEBUG["unknown_boss"].append(f"{boss_id}→{enemy_id}")

    band_id = str(record.get("bandId") or "")
    strategy = strategies.get(band_id) or {}
    trophy = _trophy_state(trophy_after)

    return {
        "brand": brand,
        "season": season or SEASON_NAME,
        "logo": logo,
        "banner": banner,
        "info_line": " ｜ ".join(
            part
            for part in (
                name,
                f"Lv.{level}" if level else "",
                server,
                f"UID {uid}" if uid else "",
            )
            if part
        ),
        "avatar": avatar,
        "name": name,
        "level": level or "",
        "server": server,
        "difficulty": DIFFICULTY_NAMES.get(
            str(record.get("modeDifficulty")), str(record.get("modeDifficulty") or "")
        ),
        "mode": MODE_NAMES.get(str(record.get("modeType")), str(record.get("modeType") or "")),
        "result_text": "模拟完成" if win else "模拟中断",
        "result_class": "win" if win else "lose",
        "round": _int(record.get("passRound")),
        "kills": _int(record.get("killCnt")),
        "duration": _duration(record.get("gameStartTs"), record.get("gameEndTs")),
        "when": _fmt_time(record.get("gameEndTs")),
        "band": strategy.get("name") or BAND_NAMES.get(band_id, band_id or "?"),
        "band_icon": strategy.get("iconUrl") or BAND_ICON.format(band_id=band_id),
        "units": units,
        "unit_count": len(units),
        "ghosts": [0] * max(0, 10 - len(units)),
        "bonds": bond_rows,
        "bonds_class": "two" if len(bond_rows) > 6 else "",
        "bosses": bosses,
        "seq": index,
        "seq_total": total,
        "trophy_now": trophy_after,
        "trophy_gain": trophy_after - trophy_before,
        "trophy_icon": trophy["icon"],
        "trophy_level": trophy["level"],
        "trophy_next_at": trophy["next_at"],
        "trophy_next": trophy["next_gap"],
        "chart": _chart(records or [record]),
    }


def render_latest_text(view: dict) -> str:
    """总览卡渲染失败时的文字兜底。"""
    lines = [
        f"🛡 卫戍协议 · {view['season']} · 最新一场",
        f"{view['result_text']}　{view['difficulty']} · {view['mode']}",
        f"通过 {view['round']} 回合 ｜ 击杀 {view['kills']} ｜ 用时 {view['duration']}",
        f"开局策略：{view['band']}",
        f"当前奖杯 {view['trophy_now']}（本局 {view['trophy_gain']:+d}）· Lv.{view['trophy_level']}",
    ]
    if view["units"]:
        lines.append("阵容：" + "、".join(f"{u['name']}{u['star']}" for u in view["units"]))
    if view["bonds"]:
        lines.append("盟约：" + "、".join(f"{b['name']}{b['layer']}" for b in view["bonds"]))
    if view["bosses"]:
        lines.append("领袖：" + "、".join(f"{b['name']}{'✓' if b['killed'] else '✕'}" for b in view["bosses"]))
    return "\n".join(lines)
