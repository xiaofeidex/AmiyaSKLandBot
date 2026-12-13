# nonebot-plugin-skland（Qiz 定制分支）

基于[森空岛](https://skland.com/)的 NoneBot2 插件，查询明日方舟与终末地的游戏数据，支持签到、抽卡、肉鸽、卫戍协议与角色卡片渲染。

> 本仓库是 [FrostN0v0/nonebot-plugin-skland](https://github.com/FrostN0v0/nonebot-plugin-skland) 的**定制分支**，与上游 0.7.x 已明显分叉：
> 新增了 `/方舟数据` 档案卡、功能总览卡、卫戍协议战绩等模块，版本号独立演进（当前 `0.10.11`）。
> 与上游的差异见下方[功能差异](#与上游的主要差异)。

## 功能概览

- **账号管理**：token / cred 绑定、扫码绑定、多账号、按游戏维护默认角色、解绑、角色同步
- **明日方舟**：角色卡片（深色原版）、`/方舟数据` 档案卡（DOCTOR PROFILE）、每日签到、抽卡记录与导入、肉鸽战绩与单局详情、卫戍协议战绩、干员图鉴筛选
- **终末地**：角色卡片、每日签到、抽卡记录（自动分页）、战争回响战绩
- **图片交互**：`background` / `clue` 暗语、功能总览卡、卡片渲染失败时自动降级为文字
- **自动化**：每日 00:15 / 00:20 自动签到，每日 09:00 自动更新游戏数据
- **[罗德岛动态频道播报](docs/ricc.md)**（默认关闭）。一个 QQ 号向配置好的群发送竖版卡片，音乐帖另附最多 30 秒试听。管理员只在私聊中操作；群内可用 `动态 历史` 查看最近 10 条动态的编号列表，`动态 历史 <编号>` 查看对应卡片。

## 环境要求

- Python 3.10+
- NoneBot2 ≥ 2.4.2 + 任一 Alconna 支持的适配器（本仓库在 OneBot V11 上开发和验证）
- Playwright 浏览器环境（卡片渲染依赖 `nonebot-plugin-htmlrender`）

```bash
# 首次部署需要安装 Chromium
playwright install chromium
```

## 安装（Bot 使用者）

插件**未发布到 PyPI**，通过 GitHub Release 提供的 wheel 安装：

1. 打开 [Releases](https://github.com/xiaofeidex/AmiyaSKLandBot/releases) 下载最新的 `nonebot_plugin_skland-*.whl`
2. 在 Bot 项目使用的虚拟环境中安装：

```bash
pip install nonebot_plugin_skland-0.10.11-py3-none-any.whl
```

3. 在 Bot 项目的 `pyproject.toml` 中加载插件：

```toml
[tool.nonebot]
plugins = ["nonebot_plugin_skland"]
```

4. 升级插件时先 `nb orm upgrade`（模型有变更的版本必须执行），再重启 Bot。

## 使用

命令前缀取决于 Bot 配置（下文省略）。主指令 `skland`，别名 `sk`。

```
skland [@目标|QQ号] [-r 角色序号]
├─ guide | 总览 | 帮助 | help        功能总览卡
├─ bind <token|cred> [-u]            绑定 / 更新账号（仅私聊）
├─ qrcode                            扫码绑定
├─ unbind                            交互解绑
├─ arksign  sign|status|all          明日方舟签到 / 签到详情 / 全体签到（超管）
├─ efsign   sign|status|all          终末地签到 / 签到详情 / 全体签到（超管）
├─ char [set ark|ef <序号> | update [--all]]
├─ sync [--force] [--img] [--data] [-u]   资源同步（超管）
├─ rogue [-t 傀影|水月|萨米|萨卡兹|界园|黑流树海]
├─ rginfo <ID> [-f]                  肉鸽单局详情 / 收藏详情
├─ garrison [new|all] [-n 场次]      卫戍协议战绩
├─ gacha [-b 起始] [-l 结束]         方舟抽卡记录
├─ import <url>                      导入小黑盒抽卡记录
├─ efcard [-a] [-s]                  终末地角色卡片
├─ efwar [-s 赛季] [-w 轮换]         战争回响
├─ efgacha [-b] [-l]                 终末地抽卡记录
└─ box [筛选词...] [选项]             方舟干员查询
```

独立指令：`方舟数据 [@目标] [-r 序号]`（别名 `博士档案`、`干员档案`）——信息密度更高的浅色档案卡。

> `-r/--role` 只对**本次命令**生效，不修改默认角色；角色序号以最新 `sk char` 卡片为准。
> 绑定、解绑、账号管理、资源同步与超管全体签到不接受 `-r`。

完整命令说明、筛选词语法与效果图见 [`extras.py`](nonebot_plugin_skland/extras.py) 与 Bot 内的 `帮助` 菜单；`skland --help` 可查看文字版帮助。

## 配置

配置项统一使用 `skland__` 前缀，写在 Bot 项目的 `.env` / `.env.prod` 中。

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `skland__github_proxy_url` | `https://gh-proxy.com/` | GitHub 代理前缀；显式设为空字符串则直连 |
| `skland__github_token` | `""` | GitHub Token（只发给官方 API） |
| `skland__check_res_update` | `False` | 启动时是否检查图片资源更新 |
| `skland__auto_update_resources` | `True` | 每日 09:00 自动更新游戏数据 |
| `skland__ricc_enabled` | `False` | 加载动态任务。正式发送需管理员另行开启 |
| `skland__ricc_bot_id` | 空 | OneBot V11 机器人 QQ 号 |
| `skland__ricc_admin_id` | 空 | 唯一的私聊管理员 QQ 号 |
| `skland__ricc_source_uid` | 空 | 运营者授权且已绑定的方舟游戏 UID，必须唯一匹配 |
| `skland__ricc_groups` | `[]` | 正式群号字符串列表 |
| `skland__ricc_test_group` | 空 | 独立测试群号，不能出现在正式列表 |
| `skland__ricc_interval` | `900` | 频道检查周期，单位秒，最低 60 |
| `skland__ricc_quiet_start` / `skland__ricc_quiet_end` | `0` / `8` | 北京时间静默起止小时，包含开始、不含结束 |
| `skland__ricc_backlog_limit` | `3` | 每群自动补发上限，超过后等待管理员处理 |
| `skland__ark_portrait_cache_enabled` | `False` | 渲染时顺带缓存方舟干员半身图 |
| `skland__background_source` | `default` | 角色卡背景：`default` / `Lolicon` / `random` / `{"uri": ...}` |
| `skland__endfield_background_simple` | `False` | 终末地简化背景 |
| `skland__rogue_background_source` | `rogue` | 肉鸽背景：`default` / `rogue` / `Lolicon` / `{"uri": ...}` |
| `skland__argot_expire` | `300` | 暗语消息过期秒数 |
| `skland__render_scale` | `2.0` | 卡片截图倍率 |
| `skland__brand_name` | `Amiya Bot` | 卡片与页脚显示的 Bot 名称 |
| `skland__rogue_panel_enabled` | `True` | 档案卡是否展示集成战略汇总 |
| `skland__rogue_panel_ttl` | `600` | 集成战略汇总缓存秒数 |
| `skland__ark_card_cache_ttl` | `120` | 角色卡缓存秒数 |
| `skland__ark_card_cache_max_entries` | `64` | 角色卡缓存条目上限 |
| `skland__gacha_render_max` | `30` | 方舟抽卡单图卡池上限 |
| `skland__ef_gacha_render_max` | `5` | 终末地每页每类卡池上限 |
| `skland__roster_render_max` | `16` | 干员图鉴单图干员上限 |
| `skland__render_timeout` | `180000` | 截图超时（毫秒） |
| `skland__roster_render_format` | `jpeg` | 干员图格式：`png` / `jpeg` |
| `skland__roster_jpeg_quality` | `90` | 干员 JPEG 质量（1–100） |

## 与上游的主要差异

| 方向 | 上游 0.7.4 | 本分支 0.10.11 |
| --- | --- | --- |
| 角色档案卡 | 仅深色角色卡 | 新增独立指令 `/方舟数据`（DOCTOR PROFILE 浅色卡） |
| 功能总览 | 无 | `skland guide` + 总览卡模板 |
| 卫戍协议 | `-i/-f/-a`，依赖数据库存储 | `new/all/-n`，直接读取接口，3 套视图模板 |
| 品牌化 | 无 | `brand_name`、`render_scale`、`rogue_panel_*` 配置 |
| 图片帮助 | 支持 PicMenu Next | 暂未接入 |
| 版本号 | 0.7.x（跟随 PyPI） | 0.9.x → 0.10.x 独立演进 |

> 因此**不能直接用上游代码覆盖本仓库**，同步上游改动应按功能手工 cherry-pick。

## 开发

开发环境、分支约定、发版流程见 [CONTRIBUTING.md](CONTRIBUTING.md)，代码结构见 [docs/architecture.md](docs/architecture.md)。

```bash
git clone https://github.com/xiaofeidex/AmiyaSKLandBot.git
cd nonebot-plugin-skland
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
python -m build --wheel
```

## 鸣谢

- [NoneBot2](https://nonebot.dev/)、[Alconna](https://github.com/ArcletProject/Alconna)
- [FrostN0v0/nonebot-plugin-skland](https://github.com/FrostN0v0/nonebot-plugin-skland)（本项目的上游）
- [nonebot-plugin-htmlrender](https://github.com/kexue-z/nonebot-plugin-htmlrender)、[nonebot-plugin-argot](https://github.com/KomoriDev/nonebot-plugin-argot)
- [yuanyan3060/ArknightsGameResource](https://github.com/yuanyan3060/ArknightsGameResource)（游戏数据）

## 声明

本项目仅供学习交流使用，数据由[森空岛](https://skland.com/)提供，请勿用于商业用途。
token、cred 等均为敏感凭证，请勿交给不信任的 Bot 所有者。

## License

[MIT](LICENSE)，版权归原作者 FrostN0v0 所有；本分支的修改同样以 MIT 协议发布。
