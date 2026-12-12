"""功能总览卡的数据源。

这里维护「用户视角的功能条目」，不是 Alconna 的原始子命令树——
因为一个功能可能对应多条指令（例如肉鸽有 6 个主题），
而且分组、描述、示例都需要人工措辞。

条目里的 `cmd` 与 matcher.py 的实际指令保持一致；
改指令时记得同步这里（`scripts/check_help_overview.py` 会做校验）。
"""

from __future__ import annotations

# 仅私聊管理员可用的动态管理命令不进入公开功能总览。
FEATURES: list[dict] = [
    # ---------------- 账号与角色 ----------------
    {
        "block": {"kicker": "开始使用", "title": "账号与角色", "accent": "neutral", "span": "full"},
        "items": [
            {
                "title": "扫码绑定",
                "desc": "用森空岛 App 扫码，确认角色后完成绑定",
                "cmd": "skland qrcode", "alias": "扫码绑定",
            },
            {
                "title": "森空岛绑定",
                "desc": "通过凭证新增账号，或更新已有账号",
                "cmd": "skland bind <token|cred>", "alias": "森空岛绑定",
            },
            {
                "title": "账号角色管理",
                "desc": "查看角色序号，分别选择两游戏的默认角色",
                "cmd": "skland char",
            },
            {
                "title": "森空岛解绑",
                "desc": "按账号选择解绑，保留其他账号的记录",
                "cmd": "skland unbind", "alias": "森空岛解绑",
            },
        ],
    },
    # ---------------- 明日方舟 ----------------
    {
        "block": {"kicker": "ARKNIGHTS", "title": "明日方舟", "accent": "ark", "span": "half"},
        "items": [
            {
                "title": "方舟角色卡片",
                "desc": "理智、基建、招募与角色状态一图查看",
                "cmd": "skland", "alias": "sk",
            },
            {
                "title": "明日方舟签到",
                "desc": "签到本人全部角色，也可按序号选择",
                "cmd": "skland arksign sign --all", "alias": "明日方舟签到",
            },
            {
                "title": "签到详情",
                "desc": "查看签到结果与失败原因",
                "cmd": "skland arksign status", "alias": "签到详情",
            },
            {
                "title": "博士档案",
                "desc": "一眼看完账号、实时状态、集成战略与基建",
                "cmd": "方舟数据 [@某人] [-r 序号]",
                "alias": "方舟数据",
            },
            {
                "title": "方舟干员",
                "desc": "按星级、职业、潜能或练度筛选干员",
                "cmd": "skland box [筛选词]",
            },
            {
                "title": "肉鸽战绩",
                "desc": "查看各集成战略主题的生涯与历史战绩，主题可换 水月/萨米/界园/树海",
                "cmd": "skland rogue --topic <主题>", "alias": "傀影肉鸽",
            },
            {
                "title": "卫戍战绩",
                "desc": "查看卫戍协议历史战绩、常用盟约与最近对局",
                "cmd": "skland garrison", "alias": "卫戍战绩",
            },
            {
                "title": "战绩详情",
                "desc": "查看肉鸽单局详情与收藏记录",
                "cmd": "skland rginfo <ID>",
            },
            {
                "title": "方舟抽卡记录",
                "desc": "查看抽卡统计与卡池出货记录",
                "cmd": "skland gacha",
            },
            {
                "title": "导入抽卡记录",
                "desc": "将小黑盒导出的链接导入对应角色",
                "cmd": "skland import <链接>",
            },
        ],
    },
    # ---------------- 终末地 ----------------
    {
        "block": {"kicker": "ENDFIELD", "title": "明日方舟：终末地", "accent": "ef", "span": "half"},
        "items": [
            {
                "title": "终末地角色卡片",
                "desc": "查看终末地面板与养成状态",
                "cmd": "skland efcard",
            },
            {
                "title": "终末地签到",
                "desc": "签到本人全部终末地角色",
                "cmd": "skland efsign sign --all", "alias": "终末地签到",
            },
            {
                "title": "签到详情",
                "desc": "查看终末地签到结果和失败原因",
                "cmd": "skland efsign status", "alias": "终末地签到详情",
            },
            {
                "title": "战争回响",
                "desc": "查看赛季奖励、轮换战绩与通关编队",
                "cmd": "skland efwar",
            },
            {
                "title": "终末地抽卡记录",
                "desc": "获取并展示终末地抽卡记录",
                "cmd": "skland efgacha",
            },
        ],
    },
    # ---------------- 图片交互 ----------------
    {
        "block": {"kicker": "探索更多", "title": "图片交互", "accent": "neutral", "span": "half", "col": 2},
        "items": [
            {
                "title": "暗语",
                "desc": "回复卡片，获取背景原图或线索板",
                "cmd": "background / clue",
            },
            {
                "title": "资源同步",
                "desc": "手动更新游戏数据与图片资源（管理员）",
                "cmd": "skland sync --data",
            },
        ],
    },
]


def build_overview(*, brand: str = "Amiya Bot", version: str = "v0.8.0") -> dict:
    """生成功能总览卡的视图数据（编号从 1 开始全局连续）。"""
    blocks: list[dict] = []
    index = 1
    for group in FEATURES:
        block = dict(group["block"])
        items = []
        for item in group["items"]:
            items.append({**item, "no": f"{index:02d}"})
            index += 1
        block["items"] = items
        blocks.append(block)

    return {
        "brand": brand,
        "version": version,
        "total": index - 1,
        "kicker": "森空岛 / 使用档案",
        "title": "功能总览",
        "subtitle": "账号、游戏数据与图片交互，一份档案快速查阅",
        "guide": [
            "按栏目查找功能，使用编号或功能名称查看完整用法",
            "游戏查询使用对应游戏的默认角色；多角色账号可先确认当前选择",
        ],
        "blocks": blocks,
        "footer": {
            "left": "查看详情 / 帮助 森空岛 <功能名称或编号>",
            "right": f"Deployed by 七罪Qiz　·　Generated by {brand}",
        },
    }
