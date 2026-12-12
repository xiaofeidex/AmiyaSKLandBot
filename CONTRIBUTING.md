# 协作与开发指南

本仓库从「传 wheel 包」切换为「GitHub 仓库 + 分支 + PR + Release 出包」。下面是如何在本地跑起来、如何改、如何发版。

## 1. 首次准备

```bash
git clone https://github.com/xiaofeidex/AmiyaSKLandBot.git
cd nonebot-plugin-skland

python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate

pip install -e ".[dev]"
```

需要渲染卡片时再装浏览器：

```bash
playwright install chromium
```

## 2. 本地联调

有两种方式，按需选择。

### 方式 A：独立调试 Bot（推荐，不污染生产 Bot）

在仓库同级新建一个最小 NoneBot 项目，用 `plugin_dirs` 指向本仓库父目录，或直接把本仓库软链接进它的 `plugins/`：

```text
调试项目/
├─ pyproject.toml        # [tool.nonebot] plugin_dirs = ["plugins"]
├─ .env                  # DRIVER=~fastapi 等
└─ plugins/
   └─ nonebot_plugin_skland -> 本仓库的 nonebot_plugin_skland（目录联接/软链接）
```

Windows 建立目录联接：

```powershell
New-Item -ItemType Junction -Path .\plugins\nonebot_plugin_skland -Target ..\nonebot-plugin-skland\nonebot_plugin_skland
```

改代码后重启调试 Bot 即可生效。

### 方式 B：装进现有 Bot 的虚拟环境

```bash
# 在 Bot 的 venv 里执行一次，之后本仓库就是插件源码
pip install -e /path/to/nonebot-plugin-skland
```

> 生产 Bot 正在运行 `pip install` 会替换已安装的发行包，**必须重启 Bot 才生效**；切换前建议先备份当前 wheel：
> `pip download --no-deps --no-binary :all: nonebot-plugin-skland -d backup/`（或直接保存 Release 里的 whl）。
> 如果要回滚，重新 `pip install --force-reinstall --no-deps 旧 wheel` 即可。

## 3. 分支与提交流程

- `main` 始终可发布，禁止直接 push（在 GitHub 仓库设置里开启分支保护，要求 PR + 至少 1 个 review）。
- 从 `main` 开分支：

| 前缀 | 用途 | 示例 |
| --- | --- | --- |
| `feat/` | 新功能 | `feat/ef-war-echoes-week` |
| `fix/` | 修 bug | `fix/sign-cache-format` |
| `refactor/` | 重构 | `refactor/binding-plan` |
| `docs/` | 文档 | `docs/contributing` |
| `chore/` | 依赖/CI | `chore/bump-actions` |

- 提交信息用 Conventional Commits：`feat: ...` / `fix: ...` / `docs: ...` / `chore: ...`，一句话说清「改了什么、为什么」。
- 一个 PR 只做一件事；涉及界面卡片的改动请附截图。
- 合并方式统一用 **Squash and merge**，保持 `main` 历史线性。

### PR 检查清单

- [ ] `python -m compileall -q nonebot_plugin_skland` 通过
- [ ] `ruff check .` 通过（新代码至少不新增告警）
- [ ] 改动了 `model.py` 时**已新增迁移**（见 §5）
- [ ] 新指令已在 `matcher.py` 注册，并在 `__init__.py` 里 `assign`，且同步了 `extras.py` / `help_overview.py`
- [ ] 新配置项已同步 README 配置表，并给了合理默认值
- [ ] 卡片渲染改动能给出实际截图；渲染失败有文字兜底
- [ ] 不提交 `.env`、数据库、缓存、用户数据

## 4. 代码约定（与本仓库既有风格保持一致）

- **命令层**：`commands/*` 只做交互与编排；网络调用放 `services/*`，HTTP 与签名放 `api/*`。
- **惰性 import**：`__init__.py` 的 handler 内部再 import 具体实现，避免启动期循环依赖。
- **事务纪律**：handler 里的 `session.rollback()` / `commit()` 是有意为之（先结束读事务再发网络请求/发消息）。
  `commit` 之后 ORM 属性会过期，**必须先取成普通字符串**再用，否则触发 `MissingGreenlet`。
- **凭证刷新**：凡是需要账号凭证的调用，一律套 `@refresh_credentials`。
- **异常边界**：业务异常继承 `SklandException`；只在命令边界捕获并转成用户可读文案。
- **渲染兜底**：任何 `render_*` 抛异常时都要降级成文字（参考 `fallback_text`、`render_*_text`）。
- **新增界面**：视图数据在 Python 端算成成品字符串/URL，模板只负责排版（见 `ark_profile.py`）。

## 5. 数据库变更

模型在 `nonebot_plugin_skland/model.py`，迁移在 `nonebot_plugin_skland/migrations/`（Alembic，head 当前为 `6f2c3a9b8d71`）。

改表步骤：

```bash
# 1. 修改 model.py
# 2. 生成迁移（在 NoneBot 项目根目录执行，确保 nonebot_plugin_orm 已安装）
nb orm revision -m "add xxx table"
# 3. 检查生成的 migrations/*.py 后
nb orm upgrade
```

迁移文件随包发布（`pyproject.toml` 的 `package-data` 已包含 `migrations/*.py`），Bot 升级 wheel 后必须执行 `nb orm upgrade`。

## 6. 版本与发版

**版本号有两处，必须同步修改**：

- `nonebot_plugin_skland/version.py` 的 `VERSION`
- `pyproject.toml` 的 `version`

发布流程：

```bash
# 1. 从 main 切出 release 分支（可选），确认测试通过
# 2. 同步 bump 版本号，提交
git commit -m "chore: bump version to 0.10.12"

# 3. 打 tag 并推送（触发 CI 自动构建 wheel + 创建 Release）
git tag v0.10.12
git push origin main --tags
```

CI（`.github/workflows/release.yml`）会：

1. `python -m build --wheel`
2. 校验 wheel 内含 `resources/` 与 `migrations/`
3. 创建 GitHub Release，附带 `nonebot_plugin_skland-0.10.12-py3-none-any.whl`

Bot 侧升级：

```bash
pip install --force-reinstall --no-deps nonebot_plugin_skland-0.10.12-py3-none-any.whl
nb orm upgrade
# 重启 Bot
```

> 没有变更数据库的补丁版本可以不执行 `nb orm upgrade`，但执行一次无副作用。

## 7. 与上游同步

上游是 [FrostN0v0/nonebot-plugin-skland](https://github.com/FrostN0v0/nonebot-plugin-skland)，与本分支已深度分叉（详见 README 差异表）。

- 建议只针对**具体功能/修复**去 upstream 查对应 commit，手工移植（cherry-pick 单文件），不要整包 merge。
- 移植后重点回归：绑定/解绑、两种角色卡、签到缓存格式、抽卡分页、数据库迁移链。

## 8. 目录速查

```
nonebot_plugin_skland/
├─ matcher.py          命令树（唯一入口定义）
├─ __init__.py         插件元数据 + 子命令 assign
├─ hook.py             启动/关闭钩子、快捷指令
├─ config.py           配置与目录常量
├─ model.py / db_handler.py / account.py   数据模型与账号逻辑
├─ services/           绑定、签到、抽卡、资源、肉鸽汇总
├─ api/                森空岛与官网接口（签名、登录）
├─ commands/           各指令 handler（endfield/ 为终末地）
├─ schemas/            Pydantic 模型
├─ render.py           模板 → 图片
├─ ark_profile.py      `/方舟数据` 视图装配
├─ garrison.py         卫戍协议视图构建
├─ help_overview.py    功能总览卡数据源
├─ data_source.py      游戏数据下载/校验/加载
├─ download.py         GitHub 数据下载客户端
├─ resources/          模板、字体、图片
└─ migrations/         Alembic 迁移
```
