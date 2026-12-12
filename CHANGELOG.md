# Changelog

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 `MAJOR.MINOR.PATCH`。
本仓库自 0.10.11 起纳入 Git 管理；更早的 0.9.x–0.10.10 只以 wheel 形式分发，历史记录未完整保留。

## [Unreleased]

### 计划

- 接入 PicMenu Next 图片帮助（对齐上游）
- 卫戍协议收藏列表（需要新增数据库表与迁移）

## [0.10.11] - 2026-11-27

### 新增

- 独立指令 `/方舟数据`（别名 `博士档案`、`干员档案`）：DOCTOR PROFILE 浅色档案卡，含实时数据 8 格、集成战略汇总与基建全房间
- `skland guide` 功能总览卡（`help_overview.py` + 模板）
- 卫戍协议战绩：生涯首页、近 N 场网格总览、单场详情三种视图
- 终末地抽卡记录：JS 前端分页 + 逐页截图，支持武器池与联合池
- 战争回响战绩卡
- 配置项 `brand_name`、`render_scale`、`rogue_panel_enabled`、`rogue_panel_ttl`

### 变更

- 角色卡缓存改为按账号代际失效的 TTL 缓存
- 数据资源更新统一入口并加全局锁，失败保留旧数据

### 修复

- 绑定/解绑改为「计划 → 用户确认 → 事务内重校验」，避免并发下角色错绑
- 签到详情缓存格式升级，并给出旧格式提示

[0.10.11]: https://github.com/xiaofeidex/AmiyaSKLandBot/releases/tag/v0.10.11
