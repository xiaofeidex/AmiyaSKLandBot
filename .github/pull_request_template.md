## 这个 PR 做了什么

<!-- 一两句话说明改动和动机 -->

## 类型

- [ ] 新功能（feat）
- [ ] 修复（fix）
- [ ] 重构（refactor）
- [ ] 文档 / CI / 依赖（docs / chore）

## 检查清单

- [ ] `python -m compileall -q nonebot_plugin_skland` 通过
- [ ] `ruff check .` 未新增告警
- [ ] 改动了 `model.py` 时已新增 Alembic 迁移
- [ ] 新指令已在 `matcher.py` 注册、`__init__.py` assign，并同步 `extras.py` / `help_overview.py`
- [ ] 新配置项已更新 README 配置表
- [ ] 卡片/图片类改动附了截图；渲染失败仍有文字兜底
- [ ] 未提交 `.env`、数据库、缓存或用户数据

## 影响范围

<!-- 涉及哪些命令/表/模板；是否需要 nb orm upgrade；是否影响已有用户数据 -->

## 截图（可选）

<!-- 卡片、帮助菜单等界面改动请贴图 -->
