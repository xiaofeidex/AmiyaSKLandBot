# 给部署 Agent 的罗德岛动态频道交接单

请在 qz 指定的 NoneBot2 实例上部署 `feat/ricc-broadcast`，完成能独立执行的检查，再把需要真人操作的 QQ 私聊指令和验收结果交给 qz。**本次只验收到独立测试群，正式群保持关闭。** 不合并主分支，不改负责微博、B 站等播报的另一套框架。

群友无需查询、绑定或订阅。插件用服务器指定的一个方舟角色读取频道，新动态直接发卡片，音乐帖再发一条最长 30 秒的试听语音。[运维手册](ricc.md) 中含正式群的示例仅供后续上线参考。

## 1. 找到部署目标，确认代码

这个仓库提供插件 `nonebot_plugin_skland`。先从启动脚本、服务定义或 Compose 找到实际 Bot 的项目目录、运行用户、解释器或容器、插件安装方式、生效配置来源和 ORM 数据库。确认接入 OneBot V11，只有一个进程负责频道调度。不要额外启动连接同一 QQ 或共用生产数据库的副本，原插件还有签到等定时任务。

如果还没有分支副本，在独立目录拉取。已拿到代码可直接核对提交。

```sh
git clone --single-branch --branch feat/ricc-broadcast https://git.backcits.com/qizuiQIZ/QIZamiyaSKlandBot.git QIZamiyaSKlandBot-ricc
cd QIZamiyaSKlandBot-ricc
```

```sh
git status --short --branch
git rev-parse HEAD
git ls-remote --heads origin refs/heads/feat/ricc-broadcast
```

核对 `origin` 指向上述 Gitea 仓库，记录提交。若独立副本已在该分支且工作区干净，可用 `git pull --ff-only origin feat/ricc-broadcast` 更新后重新核对。保留本地修改，避免直接切换运行中的源码目录。遇到私库认证问题，请 qz 在本机授权 Git。

**先辨认是否已经上线。** 如发现已有正式群、启用记录或待发任务，保留配置与数据库，改用隔离测试环境。清空正式群列表会跳过相关待发任务，重启也会保留播报开关。若没有获准操作的实例，先完成本地检查，再说明缺少的部署条件。

## 2. 一次收齐缺项，配置测试范围

先核对机器人 QQ、唯一管理员 QQ、已授权且已绑定的明日方舟角色 UID 和独立测试群号。只把缺项汇总后一次性问 qz。确认机器人已进测试群，管理员能与它私聊。账号凭据留在服务器上。

先准备以下配置，等第 3 节停服并备份后再写入。将四个占位符替换为对应的纯数字，核实没有更高优先级的环境变量覆盖。以下仅用于**首次部署或全新隔离环境**。

```dotenv
SKLAND__RICC_ENABLED=true
SKLAND__RICC_BOT_ID=<机器人QQ>
SKLAND__RICC_ADMIN_ID=<管理员QQ>
SKLAND__RICC_SOURCE_UID=<方舟角色UID>
SKLAND__RICC_TEST_GROUP=<测试群号>
SKLAND__RICC_GROUPS=[]
SKLAND__RICC_INTERVAL=900
SKLAND__RICC_QUIET_START=0
SKLAND__RICC_QUIET_END=8
SKLAND__RICC_BACKLOG_LIMIT=3
```

- `ENABLED=true` 加载功能，`GROUPS=[]` 让正式群数量保持为零。测试群单独配置。所有身份和群范围都由服务器管理。
- 采集 UID 用游戏内角色 UID。按 `nonebot_plugin_skland/api/ricc.py` 的 `lookup_source` 核对唯一绑定，角色的 `app_code` 为 `arknights`，`uid` 和 `role_id` 都等于配置值。关联账号须有森空岛身份和授权。只检查匹配数和授权是否存在，不输出令牌。
- 若仅有 cred、缺少授权或绑定不唯一，交给账号本人通过原插件处理。不要轮试其他用户、改绑定或索要密码。配置、数据库及备份留在受控位置，禁止提交进仓库。

## 3. 安装、迁移并检查启动

1. 在独立开发环境、插件仓库根目录运行以下离线测试。测试使用临时 SQLite 和模拟请求，不会向 QQ 发消息。不要在运行中的 Bot 环境装开发依赖。

   ```sh
   python -m pip install -e ".[dev]"
   python -m pytest tests -q
   ```

2. 确认目标运行环境为 Python 3.10 或更高版本，原有 htmlrender 能启动 Playwright Chromium。在实际服务用户或容器内执行 `ffmpeg -version`、`ffmpeg -decoders` 和 `ffmpeg -encoders`，检查 MP3 解码与 `libmp3lame` 编码。缺依赖时按现有部署方式补齐。
3. 记录原提交、安装包或镜像标识，保留可回退的副本。停掉获准更新的目标实例，备份原配置和数据库并检查备份可读。SQLite 用备份接口或 `.backup`，其他数据库用对应的一致性备份工具。确认目标库和恢复路径后再迁移。
4. 在 Bot 实际加载的 `.env.prod`、`.env` 或容器环境中只更新第 2 节列出的键。沿用现有安装方式，选择下表中适用的一行。分支版本仍为 `0.10.11`，单看版本号无法证明更新成功。

| 部署方式 | 操作 |
| --- | --- |
| 可编辑安装 | 在插件仓库根目录用目标虚拟环境的 `python -m pip install -e .`，保留这个源码目录。 |
| wheel | 在独立构建环境执行 `python -m build --wheel` 和 `python scripts/verify_wheel.py dist/nonebot_plugin_skland-0.10.11-py3-none-any.whl`。将产物交给目标环境，依赖已齐全时在 wheel 所在目录执行 `python -m pip install --force-reinstall --no-deps ./nonebot_plugin_skland-0.10.11-py3-none-any.whl`。 |
| 容器或锁文件 | 按原构建流程把插件来源指向核对过的提交或本次 wheel。保留持久卷和环境配置，用新镜像执行迁移，再重建目标服务。避免只在宿主机或临时容器内安装。 |

5. 切到 **Bot 项目根目录**，在与服务相同的环境执行下列检查。确认输出路径确实指向新插件，并包含 `ricc/service.py`、`resources/templates/ricc.html.jinja2`、`resources/fonts/ricc/` 和本次迁移文件，排除旧包遮蔽。

   ```sh
   python -m pip check
   python -c "import importlib.util as u; print(u.find_spec('nonebot_plugin_skland').origin)"
   ```

6. 确认 Bot 加载该插件，检查待执行的 ORM 迁移。若夹带无关的未评估变更，先报告。确认后在同一 Bot 目录和环境运行 `nb orm upgrade`。本次迁移为 `6f2c3a9b8d71` → `fd3a51c984b2`。核对目标库包含 `skland_ricc_state`、`skland_ricc_post`、`skland_ricc_delivery` 三张表。失败时保留脱敏报错，禁止直接改版本记录或删表。
7. 用原方式启动目标实例，确认加载插件、OneBot V11 指定账号在线、原有功能正常、无重复调度或数据库异常。修改容器环境变量后要让容器重新读取配置。

## 4. 请 qz 在 QQ 验收

把下表中的指令按顺序交给 qz，由配置的管理员**私聊指定机器人**，逐条执行并核对结果。按实际命令前缀替换 `/`。两条试发指令都会向测试群发送真实消息，默认请在北京时间 08:00 至 23:59 操作。

| 私聊指令 | 预期结果及处理 |
| --- | --- |
| `/动态管理 状态` | 确认「已暂停」且「0 个正式群」。不符就停止试发，先检查生效配置及数据库。 |
| `/动态管理 验证` | 只读取频道，返回条数，不发群消息。若频道拒绝现有角色授权，记录脱敏提示并停止后续试发。 |
| `/动态管理 试发` | 测试群收到最新动态的卡片。在手机上看头像、字体、正文、表情和配图有无缺失或截断。 |
| `/动态管理 试发 音乐` | 先收音乐卡，再收一条最长 30 秒的 QQ 语音，手机点开可听。若上一步已完整测到音乐，可跳过重复试发。频道暂时没有音乐帖时标记待验证。 |
| `/动态管理 状态` | 检查「读取通过」「已试发」和最近同步时间。隔一个采集周期再查，确认时间推进。 |

有发送回执仍需 qz 检查手机实收效果。回执不明时先核对测试群记录，避免重复试发。音乐卡已到但语音异常时，分别记录卡片和语音结果，检查 FFmpeg 与 OneBot 语音支持。

**到期恢复需要等待真实会话到期。** 验证成功后保持进程运行，默认每 15 分钟同步一次。已读通的会话到期或被服务端判定失效，程序自动重新授权并完整读取后，状态才会显示「到期恢复通过」。无需等到续期才试发。等待期间先交付阶段报告，标明待验证，稍后让 qz 再查状态。不要重启模拟到期、修改数据库标记或提前宣告通过。

## 5. 交付结果，保持正式播报关闭

向 qz 返回下列简报。按实测填「通过 / 失败 / 待验证」，只附必要的脱敏日志，隐藏账号、群号、令牌、Cookie 和数据库连接串。

```text
部署提交与实际加载路径
实例、备份位置及回退版本
离线测试、依赖、迁移和启动结果
频道读取、定时同步、到期自动恢复
测试群卡片、音乐语音、手机实收
正式播报状态及正式群数量
剩余阻塞、相关 [RICC] 报错、下一步由谁做什么
```

本轮到此结束。只有 qz 确认读取、自动恢复、卡片和语音均通过，并另行决定上线后，才在暂停状态下按[运维手册](ricc.md)配置正式群并重启，由 qz 私聊 `/动态管理 开启`。首次开启只记录已有动态，之后再推送新帖。

## 出现异常时

- 只需暂停正式推送时，由管理员私聊 `/动态管理 暂停`，已验证的采集仍会继续。需要彻底停用时，将 `SKLAND__RICC_ENABLED=false` 写入生效配置并重启。若希望下次启用仍暂停，先执行私聊暂停。
- 若升级影响 Bot 启动或原有功能，停止目标实例，恢复原插件或镜像和原配置，核对数据库兼容性后再启动。保留新增数据，避免盲目降级或直接覆盖现库。确需恢复数据库时，先核对备份后的新增写入并与 qz 确认恢复范围。
