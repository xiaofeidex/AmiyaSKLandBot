# 架构说明

面向维护者的代码地图。版本：0.10.11（定制分支）。

## 1. 总体分层

```
matcher.py（Alconna 命令树）
   ↓ __init__.py 的 @skland.assign 惰性分发
commands/*（交互编排、消息发送）
   ↓
services/*（绑定、签到、抽卡、资源、肉鸽汇总）
   ↓
api/*（HTTP + 森空岛签名 + 登录/凭证）
   ↓
schemas/*（Pydantic 模型）
```

旁路模块：

- `model.py` / `db_handler.py` / `account.py`：ORM 与账号一致性逻辑
- `render.py` / `resources/templates`：模板渲染
- `player_data.py` / `image_cache.py`：缓存
- `data_source.py` / `download.py`：游戏数据下载与校验
- `config.py` / `hook.py` / `tasks.py`：配置、启动钩子、定时任务

## 2. 模块职责

| 模块 | 职责 |
| --- | --- |
| `__init__.py` | 插件元数据；把每个子命令绑定到 handler（`@skland.assign`）；`/方舟数据` 入口 |
| `matcher.py` | 命令树与帮助文本的唯一来源；`Namespace("skland")`，别名 `sk` |
| `hook.py` | 启动：更新数据资源、恢复快捷指令缓存、注册内置快捷指令；关闭：回写缓存 |
| `config.py` | `ScopedConfig`、`config` 单例、资源/缓存/数据目录与固定下载路径 |
| `tasks.py` | 00:15 方舟签到、00:20 终末地签到、09:00 数据更新 |
| `model.py` | `SkUser` / `Character` / `CharacterDefault` / `GachaRecord` |
| `db_handler.py` | 账号、角色、默认角色、按序号取角色、抽卡记录查询 |
| `account.py` | 用户级互斥锁、角色对账、默认角色计划、账号同步 |
| `services/binding.py` | 绑定/解绑两阶段：prepare → 用户确认 → 事务内重校验 → commit |
| `services/auth.py` | `@refresh_credentials`：cred/token 过期自动刷新并重试一次 |
| `services/sign.py` | 签到执行、签到结果 JSON 缓存、按平台格式化输出 |
| `services/gacha.py` | 方舟分页拉取、终末地 5 类池并发翻页、分组统计、小黑盒导入 |
| `services/resources.py` | 数据资源更新总入口 + 重入锁 |
| `services/rogue_summary.py` | 档案卡用 6 主题肉鸽汇总（并发 4、按角色 TTL 缓存） |
| `api/request.py` | 森空岛业务接口与签名（`get_sign_header`） |
| `api/login.py` | token→code→cred、refresh、扫码、role_token、ak cookie |
| `api/dId.py` | 设备指纹换 dId（参与签名） |
| `data_source.py` | 方舟 6 表 + PRTS 干员元数据 + 卡池详情；终末地卡池表；校验后原子发布 |
| `download.py` | GitHub 数据客户端（代理兜底、token、重试、并发）与图片资源下载器 |
| `render.py` | 每个卡片的模板、viewport、缩放、输出格式与过滤器 |
| `compact.py` | htmlrender 0.6/0.7 与 0.8 API 双栈适配 |
| `image_cache.py` | 渲染时拦截指定 CDN 图片并落盘（仅允许白名单路径） |
| `filter*.py` | 时间/颜色/图标/URL 等模板过滤器 |
| `ark_profile.py` | `/方舟数据` 视图装配（Python 端算好成品字符串） |
| `garrison.py` | 卫戍协议三种视图构建（纯计算 + 中文名表） |
| `help_overview.py` | 功能总览卡数据源（人工维护的功能条目） |
| `extras.py` | 帮助菜单用的功能说明（Markdown） |
| `exception.py` | 异常层级与并发/一致性错误 |
| `player_data.py` | ArkCard TTL 缓存（含 in-flight 合并、代际失效） |
| `version.py` | `VERSION`（卡片页脚与插件元数据共用） |

## 3. 启动流程

1. `update_data_resources(refresh_metadata=False)`：更新方舟 6 张表与终末地卡池表，失败保留旧数据
2. 加载 `shortcut.db` 中用户自定义快捷指令，清理废弃项，注册内置快捷指令
3. 可选：`check_res_update` 为真时下载图片资源
4. 关闭时回写快捷指令缓存

## 4. 关键流程

### 绑定 / 解绑

```
exclusive_account_operation(owner_id)        # 每用户互斥
→ prepare_binding_candidate(token)           # 24 位 token / 32 位 cred
→ prepare_account_binding(...)               # 生成 BoundRolesPlan
→ 渲染角色卡 → 用户「确认 / 取消」（60s）
→ commit_account_binding(prepared)           # 事务内重算 plan 比对后写入
→ ark_card_data.invalidate_account(...)
```

解绑为两段确认（选择账号 → 确认删除）。并发修改通过 `BindingStateChangedError` 携带最新 plan 回显。

### 角色卡 / 档案卡

```
目标解析 → check_user_character(app_code, role_index)
→ get_ark_card(user, character)（TTL 缓存 + 凭证刷新）
→ session.commit()
→ 渲染卡片（失败降级为文字）
```

`commit` 会让 ORM 属性过期：`uid`、`cred`、`cred_token` 等必须在 commit 前取出。

档案卡额外并发拉取 6 个肉鸽主题（失败仅省略该区块）。

### 签到

- `sign`：实时签到，逐角色输出结果
- `all`（超管）：遍历全库角色签到 → 写 `sign_result.json` → 复用 `status` 展示
- `status`：只读缓存；QQClient 用合并转发，其它平台用文本
- 每日 00:15 / 00:20 自动签到并写缓存

### 抽卡

- 方舟：access_token → grant_code(type=1) → role_token → ak cookie → 分类 → 分页 → `(gacha_ts, pos)` 去重 → 分组渲染
- 终末地：5 类池并发按 `seq_id` 翻页 → 全量成功后才写库 → 视图 → JS 分页 → 逐页截图

### 肉鸽 / 卫戍 / 战争回响

- 肉鸽：`get_rogue`；`rginfo` 通过回复消息里的 Argot 取数据或 `-r` 现查
- 卫戍：公开资源接口（赛季/LOGO/羁绊表，缓存 1h）+ `history-log`，三种视图，渲染失败退文字
- 战争回响：负数赛季号先取当前赛季回溯，再二次请求

## 5. 数据模型

| 表 | 说明 |
| --- | --- |
| `skland_user` | 账号绑定：`owner_id`、`access_token`、`cred`、`cred_token`、`skland_user_id`；唯一 `(owner_id, skland_user_id)` |
| `skland_characters` | 角色：`uid`、`role_id`、`app_code`、`channel_master_id`、`server_name`、`nickname`、`level`；唯一 `(account_id, app_code, server_id, role_id)` |
| `skland_character_default` | 插件默认角色：主键 `(owner_id, app_code)` |
| `skland_gacha_record` | 抽卡记录：`pool_id`、`item_type`、`rarity`、`gacha_ts`、`pos`；唯一 `(character_id, gacha_ts, pos)` |

迁移链：`997049a57a3a → 02e0764f579e → 220f4e0d01fd → 8e37a3c71942 → a689da19471b → 6f2c3a9b8d71`（head）。

## 6. 渲染与资源

- 模板：`ark_card`、`ark_profile`、`bound_roles`、`gacha`、`rogue`、`garrison`（3 套）、`endfield_card`、`ef_gacha`、`ef_war_echoes`、`clue`、`help_overview`、`operator_roster` 等
- 截图：`compact.template_to_pic` → `image_cache.cached_template_to_pic`
- 图片 URL：本地缓存优先，缺失回退 CDN 并登记待缓存
- 背景：`utils/background.py`，支持 `default` / `Lolicon` / `random` / `rogue` / `CustomSource`
- 游戏数据来源：`yuanyan3060/ArknightsGameResource`（方舟）、`FrostN0v0/EndfieldGachaPoolTable`（终末地卡池）、PRTS（干员筛选元数据）

## 7. 扩展指南

- **加子命令**：`matcher.py` 加子命令 → `__init__.py` 加 `assign` → `commands/` 写 handler → 同步 `extras.py` 与 `help_overview.py`
- **加卡片**：`schemas/` 定义视图模型 → 写模板 → `render.py` 加渲染函数 → handler 调用并保留文字兜底
- **加接口**：`api/request.py` 实现并处理 `code` 10000/10002/其它 → `schemas/` 定义模型 → `services/` 封装
- **加缓存**：优先复用 `player_data.py`（对象缓存）或 `services/rogue_summary.py`（TTL + 并发）模式
- **改表**：`model.py` + 新增 Alembic 迁移（见 CONTRIBUTING §5）
